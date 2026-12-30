set -eu
case "$(uname -m)" in
    x86_64) sum=7d0dbf0ce487d5c3bfec9e60d16b667a182611da053cceac690e192612a143ab ;;
    aarch64) sum=77a6618c8ab9582ea781f0b810acf1bae6b96976a5f5be42e274575368e75295 ;;
esac
file=deskdive-$(uname -m)-unknown-linux-gnu.tar.gz
work=$(mktemp -d)
curl -fsSL -o "$work/$file" "https://github.com/lymvista/DeskDive/releases/download/v0.5.2/$file"
echo "$sum  $work/$file" | sha256sum -c -
tar -xzf "$work/$file" -C "$work" deskdive
install -m 755 "$work/deskdive" /usr/local/bin/deskdive
rm -rf "$work"
# It is built for a newer glibc and says so each time; it needs nothing of it that is missing here.
/usr/local/bin/deskdive --version
