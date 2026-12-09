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
  bcrypt,
  cryptography,
  rustPlatform,
  fetchFromGitHub,
  cargo,
  rustc,
  setuptools-rust,
}: let
  pyrage = buildPythonPackage rec {
    pname = "pyrage";
    version = "1.4.0";

    src = fetchFromGitHub {
      owner = "woodruffw";
      repo = pname;
      rev = "v${version}";
      hash = "sha256-xlMN7EShww2WGRXDrIRAsC8hUdUrhv7ZThBkSwG1Xqg=";
    };

    cargoDeps = rustPlatform.fetchCargoVendor {
      inherit src;
      name = "${pname}-${version}";
      hash = "sha256-K1oLDniqOQeLMPAj8WYf4wGuNE4teqxsXWnpPJubNlQ=";
    };

    format = "pyproject";

    # maturin's TOML parser rejects the multi-line inline table used for
    # the pyo3 dependency (introduced in pyrage 1.4.0); flatten it.
    # The version guard makes sure we notice when pyrage changes its pyo3
    # dependency and this patch needs adjusting.
    postPatch = ''
      grep -q '^  version = "0.24.2",$' Cargo.toml || {
        echo "pyrage Cargo.toml changed, adjust the pyo3 inline-table patch"
        exit 1
      }
      sed -i.bak \
        -e 's/^pyo3 = {$/pyo3 = { version = "0.24.2", features = [/' \
        -e '/^  version = "0.24.2",$/d' \
        -e '/^  features = \[$/d' \
        -e 's/^  ]$/  ]}/' \
        -e '/^}$/d' \
        Cargo.toml && rm -f Cargo.toml.bak
    '';

    nativeBuildInputs = [
      cargo
      rustPlatform.cargoSetupHook
      rustPlatform.maturinBuildHook
      rustc
      setuptools-rust
    ];
  };
in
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
      bcrypt
      cryptography
      pyrage
    ];
  }
