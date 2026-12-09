{
  lib,
  buildPythonPackage,
  fetchFromGitHub,
  hatch-fancy-pypi-readme,
  hatch-vcs,
  hatchling,
  python-sbom,
  tox,
  uv,
}:

buildPythonPackage rec {
  pname = "tox-uv-bare";
  version = "1.38.0";
  pyproject = true;

  src = fetchFromGitHub {
    owner = "tox-dev";
    repo = "tox-uv";
    tag = version;
    hash = "sha256-Wdl0jZFjjwMr0KpsALBXx4/1B7RBKI4kXpWaJ/itxC8=";
  };

  build-system = [
    hatch-fancy-pypi-readme
    hatch-vcs
    hatchling
    python-sbom
  ];

  dependencies = [
    tox
  ];

  # Relax version constraints - nixpkgs versions are close enough
  pythonRelaxDeps = [ "tox" "packaging" ];

  # uv binary needs to be in PATH
  makeWrapperArgs = [
    "--prefix PATH : ${lib.makeBinPath [ uv ]}"
  ];

  pythonImportsCheck = [ "tox_uv" ];

  meta = {
    description = "Integration of uv with tox (bare package, bring your own uv)";
    homepage = "https://github.com/tox-dev/tox-uv";
    license = lib.licenses.mit;
  };
}
