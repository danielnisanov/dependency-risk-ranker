import json

import packaging.tags
import pytest
from packaging.utils import parse_wheel_filename

from dependency_risk.config import ConfigError, load_target, parse_requirements, parse_target

VALID = {
    "python_implementation": "CPython",
    "python_version": "3.12.0",
    "operating_system": "linux",
    "architecture": "x86_64",
    "libc": "glibc",
    "libc_version": "2.28",
}


def accepts(target, tags):
    return bool(parse_wheel_filename(f"pkg-1.0-{tags}.whl")[3] & target.wheel_tags)


@pytest.mark.parametrize(
    "tags",
    [
        "py3-none-any",
        "py2.py3-none-any",
        "py312-none-any",
        "cp312-cp312-manylinux_2_28_x86_64",
        "cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64",
        "cp312-cp312-manylinux2010_x86_64",
        "cp312-cp312-manylinux1_x86_64",
        "cp312-cp312-manylinux_2_28_x86_64.manylinux_2_34_x86_64",
        "cp312-abi3-manylinux_2_17_x86_64",
        "cp39-abi3-manylinux_2_28_x86_64",
        "py3-none-manylinux_2_17_x86_64",
    ],
)
def test_accepts_wheels_for_the_target(target, tags):
    assert accepts(target, tags)


@pytest.mark.parametrize(
    "tags",
    [
        "cp312-cp312-manylinux_2_29_x86_64",
        "cp312-cp312-manylinux_2_39_x86_64",
        "cp312-cp312-musllinux_1_2_x86_64",
        "cp312-cp312-manylinux_2_28_aarch64",
        "cp312-cp312-win_amd64",
        "cp312-cp312-macosx_11_0_arm64",
        "cp311-cp311-manylinux_2_28_x86_64",
        "cp313-cp313-manylinux_2_28_x86_64",
        "cp313-abi3-manylinux_2_28_x86_64",
        "cp313-cp313t-manylinux_2_28_x86_64",
        "pp310-pypy310_pp73-manylinux_2_28_x86_64",
        "py2-none-any",
    ],
)
def test_rejects_other_wheels(target, tags):
    assert not accepts(target, tags)


def test_glibc_version_comes_from_config():
    newer = parse_target({**VALID, "libc_version": "2.39"})
    assert accepts(newer, "cp312-cp312-manylinux_2_39_x86_64")
    older = parse_target({**VALID, "libc_version": "2.17"})
    assert not accepts(older, "cp312-cp312-manylinux_2_28_x86_64")
    assert accepts(older, "cp312-cp312-manylinux2014_x86_64")


def test_python_version_comes_from_config():
    newer = parse_target({**VALID, "python_version": "3.13.2"})
    assert str(newer.python_version) == "3.13.2"
    assert accepts(newer, "cp313-cp313-manylinux_2_28_x86_64")
    assert accepts(newer, "cp312-abi3-manylinux_2_28_x86_64")
    assert not accepts(newer, "cp312-cp312-manylinux_2_28_x86_64")


def test_tags_do_not_depend_on_the_local_machine(target, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("local machine was inspected")

    expected = target.wheel_tags
    for name in ("platform_tags", "_cpython_abis", "interpreter_name", "interpreter_version"):
        monkeypatch.setattr(packaging.tags, name, forbidden)
    assert parse_target(VALID).wheel_tags == expected


@pytest.mark.parametrize(
    "change",
    [
        {"operating_system": "windows"},
        {"architecture": "aarch64"},
        {"libc": "musl"},
        {"python_implementation": "PyPy"},
        {"python_version": "2.7.18"},
        {"python_version": "3.7.0"},
        {"libc_version": "2.4"},
        {"libc_version": "3.1"},
    ],
)
def test_unsupported_targets_are_errors(change):
    with pytest.raises(ConfigError):
        parse_target({**VALID, **change})


@pytest.mark.parametrize("key, base", [("python_version", "3.12.0"), ("libc_version", "2.28")])
@pytest.mark.parametrize(
    "form",
    ["{}rc1", "{}.dev1", "{}.post1", "1!{}", "{}+local", "v{}", " {}", "{}\n", "{}.0", "{}.x", "0{}", ""],
)
def test_versions_must_be_plain_numbers(key, base, form):
    with pytest.raises(ConfigError):
        parse_target({**VALID, key: form.format(base)})


@pytest.mark.parametrize("value", [None, 3.12, ["3.12.0"], "3.12", "\u0663.12.0"])
def test_python_version_must_be_a_full_version_string(value):
    with pytest.raises(ConfigError):
        parse_target({**VALID, "python_version": value})


@pytest.mark.parametrize("content", ["", "{}", "[]", '{"target_environment": []}'])
def test_malformed_config_files_are_errors(tmp_path, content):
    path = tmp_path / "target.json"
    path.write_text(content)
    with pytest.raises(ConfigError):
        load_target(path)


def test_missing_config_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError):
        load_target(tmp_path / "missing.json")


def test_load_target(tmp_path):
    path = tmp_path / "target.json"
    path.write_text(json.dumps({"target_environment": VALID}))
    assert str(load_target(path).python_version) == "3.12.0"


def test_requirements():
    parsed = parse_requirements("# comment\nFlask_Login>=2.0  # why\n\nsix\n")
    assert {n: str(r.specifier) for n, r in parsed.items()} == {"flask-login": ">=2.0", "six": ""}


@pytest.mark.parametrize(
    "text",
    ["", "# only a comment", "-r other.txt", "six==", "six\nSix", "a[b]", "a @ https://x.test/a.whl",
     "a; python_version < '3'"],
)
def test_unsupported_requirements_are_errors(text):
    with pytest.raises(ConfigError):
        parse_requirements(text)
