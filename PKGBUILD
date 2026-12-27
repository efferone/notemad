# Maintainer: efferone <efferone@proton.me>

pkgname=notemad
pkgver=0.2.0
pkgrel=1
pkgdesc="A tabbed note editor for Linux that never asks you to save"
arch=('any')
url="https://gitlab.com/efferone/notemad"
license=('GPL-3.0-or-later')
depends=('python' 'python-gobject' 'gtk4' 'libadwaita' 'gtksourceview5'
         'glib2' 'pango' 'hicolor-icon-theme')
makedepends=('python-build' 'python-installer' 'python-hatchling' 'python-wheel')
checkdepends=('python-pytest' 'python-hypothesis' 'xorg-server-xvfb')
# The release asset, not the forge-generated archive: those are rebuilt on
# demand, are not byte-stable, and use a notemad-v0.1.0/ prefix.
source=("$url/-/releases/v$pkgver/downloads/$pkgname-$pkgver.tar.gz")
sha256sums=('7a6012a38cae58a5b3b3ac91d44151f91f13122d17b8df0e7a519f9add33839f')

build() {
  cd "$pkgname-$pkgver"
  python -m build --wheel --no-isolation
}

check() {
  cd "$pkgname-$pkgver"
  # Parts of the suite build real widgets, which need a display even headless.
  xvfb-run -a python -m pytest
}

package() {
  cd "$pkgname-$pkgver"
  python -m installer --destdir="$pkgdir" dist/*.whl

  install -Dm644 data/io.gitlab.efferone.Notemad.desktop \
    "$pkgdir/usr/share/applications/io.gitlab.efferone.Notemad.desktop"
  install -Dm644 \
    notemad/data/icons/hicolor/scalable/apps/io.gitlab.efferone.Notemad.svg \
    "$pkgdir/usr/share/icons/hicolor/scalable/apps/io.gitlab.efferone.Notemad.svg"
}
