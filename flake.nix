{
  description = "Mixxx DB tools";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-24.05";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        python = pkgs.python3;
        dependencies = ps: [
          ps.tqdm
          ps.unidecode
          ps.m3u8
          ps.ffmpy
        ];
        mixxx-db-tools = python.pkgs.buildPythonApplication {
          pname = "mixxx-db-tools";
          version = "0.1.0";
          pyproject = true;
          src = ./.;
          build-system = [ python.pkgs.setuptools ];
          dependencies = dependencies python.pkgs;
          nativeCheckInputs = [ python.pkgs.pytestCheckHook ];
          pythonImportsCheck = [ "mixxx_db_tools" ];
          # `export --compat` runs ffmpeg; prefer the one already on PATH.
          makeWrapperArgs = [
            "--suffix PATH : ${pkgs.lib.makeBinPath [ pkgs.ffmpeg ]}"
          ];
          meta.mainProgram = "mixxx-db";
        };
        devPython = python.withPackages (ps: dependencies ps ++ [ ps.pytest ]);
      in
      {
        packages.default = mixxx-db-tools;

        devShells.default = pkgs.mkShell {
          packages = [
            pkgs.sqlitebrowser
            devPython
            # Runs the package from the working tree, so edits apply at once.
            (pkgs.writeShellScriptBin "mixxx-db" ''
              exec ${devPython}/bin/python -m mixxx_db_tools "$@"
            '')
          ];
          shellHook = ''
            export PYTHONPATH="$(git rev-parse --show-toplevel)/src''${PYTHONPATH:+:$PYTHONPATH}"
            export PYTHONIOENCODING=utf8
          '';
        };
      }
    );
}
