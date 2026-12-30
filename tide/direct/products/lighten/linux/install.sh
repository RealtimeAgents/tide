set -eu
work=$(mktemp -d)
url=https://github.com/RealtimeAgents/lighten/releases/download/v0.1.0/lighten_0.1.0_amd64.deb
# The release publishes no checksum; this one is of the file as downloaded.
sum=7781c0cd967e7b5774db248915ceabb33a834f7c522841f6252ccdd708cd6761
curl -fsSL -o "$work/lighten.deb" "$url"
echo "$sum  $work/lighten.deb" | sha256sum -c -
# Not with apt: the package asks for Ubuntu 24.04, and for the libraries of its windows, which its command
# for a terminal does not use.
dpkg-deb -x "$work/lighten.deb" "$work/lighten"
mv "$work/lighten/usr/lib/lighten" /opt/lighten
ln -s /opt/lighten/ra-desktop /usr/local/bin/ra-desktop
# Where it reads its keys.
apt-get update
apt-get install -y gnome-keyring patchelf
rm -rf /var/lib/apt/lists/*
# It does not start with the sandbox's C library, which is Ubuntu 22.04's. It gets that of Ubuntu 24.04, for
# itself alone.
url=https://snapshot.ubuntu.com/ubuntu/20261011T000000Z/pool/main/g/glibc/libc6_2.39-0ubuntu8.9_amd64.deb
sum=ff5557d99b51f761c4b7c92368b9cc45565eda17df9bf9eb4b134d09825008be
curl -fsSL -o "$work/libc6.deb" "$url"
echo "$sum  $work/libc6.deb" | sha256sum -c -
dpkg-deb -x "$work/libc6.deb" "$work/libc6"
mkdir /opt/glibc-2.39
cp -a "$work"/libc6/usr/lib/x86_64-linux-gnu/*.so* /opt/glibc-2.39
patchelf --set-interpreter /opt/glibc-2.39/ld-linux-x86-64.so.2 --force-rpath --set-rpath /opt/glibc-2.39 \
  /opt/lighten/ra-desktop
rm -rf "$work"
ra-desktop --help 2>&1 | grep run-task
