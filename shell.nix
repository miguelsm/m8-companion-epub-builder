{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  packages = [
    pkgs.imagemagick
    pkgs.pandoc
    pkgs.wget
    (pkgs.python3.withPackages (pythonPackages: [
      pythonPackages.beautifulsoup4
      pythonPackages.lxml
    ]))
  ];
}
