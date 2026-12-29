{
  description = "Daily-frequency trading system";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs =
    { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
    in
    {
      # Nix provides Python and the tools. uv installs the Python packages at the
      # exact versions and hashes in uv.lock, because NautilusTrader is not in nixpkgs.
      devShells.${system}.default = pkgs.mkShellNoCC {
        packages = [
          pkgs.python313
          pkgs.uv
          pkgs.just
          pkgs.ruff
          pkgs.curl
          pkgs.git
        ];

        # Use the Python above; never let uv download one (it would not run on NixOS).
        UV_PYTHON = "${pkgs.python313}/bin/python3.13";
        UV_PYTHON_DOWNLOADS = "never";

        # Prebuilt wheels expect these libraries in a standard location.
        LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [
          pkgs.stdenv.cc.cc.lib
          pkgs.zlib
        ];
      };

      formatter.${system} = pkgs.nixfmt;
    };
}
