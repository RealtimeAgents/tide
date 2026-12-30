set -eu
url=https://github.com/Mars-CRM-Agent/OpenSkydive/releases/download/v0.1.67/OpenSkydive-0.1.67.zip
sum=61a77e36b84210d2d92cf1dc914cb5288ef897f7d11cf26d82d3bdf709e1229d
work=$(mktemp -d)
curl -fsSL -o "$work/openskydive.zip" "$url"
echo "$sum  $work/openskydive.zip" | shasum -a 256 -c -
ditto -x -k "$work/openskydive.zip" /Applications
codesign --verify --deep --strict /Applications/OpenSkydive.app

# What it hears a spoken task with, where it would download it to itself: a runtime, a file that wants, and
# the model. The addresses and checksums are those in its src/voice/catalog.js.
voice=~/.local/state/openskydive/voice
runtime=$voice/runtime/sherpa-onnx-2.0.4
model=$voice/models/x-asr-zh-en
releases=https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models
fetch() {
  curl -fsSL -o "$work/$1" "$2"
  echo "$3  $work/$1" | shasum -c -
}
fetch node.tgz https://registry.npmjs.org/sherpa-onnx-node/-/sherpa-onnx-node-2.0.4.tgz \
  540c29d6fb208c51fb93d3b22e202574aba3cc4196edf52a5f104b8187f1200e2742824be6c1dba6e300fb17d3d1ba3a5c822538c3d050c4c769547debef8184
fetch arm64.tgz https://registry.npmjs.org/sherpa-onnx-darwin-arm64/-/sherpa-onnx-darwin-arm64-2.0.4.tgz \
  b3835c914d875c1f9c7565442cc9d219c4c4ccf5170789471a2a44488b825a751db0b584ebc6261aec5ccf2920696a9c8b9b87169d92cddd7d611723b1202fe1
fetch silero_vad.onnx $releases/silero_vad.onnx \
  9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6
fetch model.tar.bz2 $releases/sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05.tar.bz2 \
  8a6fca056e1a342546edd78be4d50274e2c01898e7b8ae8fc336f6410319c399
mkdir -p "$runtime/node_modules/sherpa-onnx-node" "$runtime/node_modules/sherpa-onnx-darwin-arm64" "$model"
tar -xf "$work/node.tgz" -C "$runtime/node_modules/sherpa-onnx-node" --strip-components=1
tar -xf "$work/arm64.tgz" -C "$runtime/node_modules/sherpa-onnx-darwin-arm64" --strip-components=1
mv "$work/silero_vad.onnx" "$runtime/"
tar -xf "$work/model.tar.bz2" -C "$model"
rm -rf "$work"
