{
  lib,
  buildPythonPackage,
  uv-build,
  requests,
  pyyaml,
  execnet,
  remote-pdb,
  py,
  configupdater,
  setuptools,
  jinja2,
  src,
  version,
}:
buildPythonPackage {
  pname = "batou";
  inherit version;
  pyproject = true;
  inherit src;

  build-system = [
    uv-build
  ];

  dependencies = [
    requests
    pyyaml
    execnet
    remote-pdb
    py
    configupdater
    setuptools
    jinja2
  ];
}
