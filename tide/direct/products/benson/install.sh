set -eu
url=https://github.com/kenveroworks/benson/releases/download/v1.2.4/Benson-v1.2.4-macos-arm64.zip
sum=2a7f98eec40e0ad7654f638482cf9319c30cfa69b0a715f5dffd6f8a4b87f0a8
work=$(mktemp -d)
curl -fsSL -o "$work/benson.zip" "$url"
echo "$sum  $work/benson.zip" | shasum -a 256 -c -
ditto -x -k "$work/benson.zip" "$work"
mv "$work/Benson.app" /Applications/Benson.app
rm -rf "$work"
codesign --verify --deep --strict /Applications/Benson.app

# Its voice pack, which its setup fetches as well (466 MB): Parakeet v2, which writes down what is said in
# English, and Silero, which notices that somebody speaks. start.sh puts it where Benson looks for it, so
# that a Benson that is only typed to starts without it.
pack=~/Library/Application\ Support/benson-voice-pack
mkdir -p "$pack"
cat >"$pack/files" <<END
46de1a6fe2e49d19a2125bc91acf020df7f2aea84ba821532aade8427a440b05  parakeet-tdt-0.6b-v2/Decoder.mlmodelc/analytics/coremldata.bin
d200ca07694a347f6d02a3886a062ae839831e094e443222f2e48a14945966a8  parakeet-tdt-0.6b-v2/Decoder.mlmodelc/coremldata.bin
90a279b822496316458febc0ce761ab05954fadd9d66aa97bea077a35fc8f2b2  parakeet-tdt-0.6b-v2/Decoder.mlmodelc/metadata.json
7b95a5a6b672c652000348a67b6d4d92bb8e176b978c6666fe73c28a4d7ec579  parakeet-tdt-0.6b-v2/Decoder.mlmodelc/model.mil
27d26890221d82322c1092fd99d7b40578e435d5cf4b83c887c42603caf97aba  parakeet-tdt-0.6b-v2/Decoder.mlmodelc/weights/weight.bin
42e638870d73f26b332918a3496ce36793fbb413a81cbd3d16ba01328637a105  parakeet-tdt-0.6b-v2/Encoder.mlmodelc/analytics/coremldata.bin
4def7aa848599ad0e17a8b9a982edcdbf33cf92e1f4b798de32e2ca0bc74b030  parakeet-tdt-0.6b-v2/Encoder.mlmodelc/coremldata.bin
58222fbc48c13c49d9715567803cd50cb9c23e4360462e0f8ffcea59a2c73c63  parakeet-tdt-0.6b-v2/Encoder.mlmodelc/metadata.json
ed7b19156ca29fa7dfd6891deb9fda4b0e8893f68597c985d135736546a43808  parakeet-tdt-0.6b-v2/Encoder.mlmodelc/model.mil
4adc7ad44f9d05e1bffeb2b06d3bb02861a5c7602dff63a6b494aed3bf8a6c3e  parakeet-tdt-0.6b-v2/Encoder.mlmodelc/weights/weight.bin
f1183ba213bb94a918c8d2cad19ab045320618f97f6ca662245b3936d7b090f7  parakeet-tdt-0.6b-v2/JointDecision.mlmodelc/analytics/coremldata.bin
e2c6752f1c8cf2d3f6f26ec93195c9bfa759ad59edf9f806696a138154f96f11  parakeet-tdt-0.6b-v2/JointDecision.mlmodelc/coremldata.bin
ba8d309417b9acd4a175fdb15687de6a941db2f5b06666a60e7cf3cc8e2d3c3c  parakeet-tdt-0.6b-v2/JointDecision.mlmodelc/metadata.json
93bf82042235127cb81ab537dcae47a1c2e7e242ce4ffdaf772981b45eedc4f0  parakeet-tdt-0.6b-v2/JointDecision.mlmodelc/model.mil
ca22a65903a05e64137677da608077578a8606090a598abf4875fa6199aaa19d  parakeet-tdt-0.6b-v2/JointDecision.mlmodelc/weights/weight.bin
03ab3c1327a054c54c07a40325db967ec574f2c91dcc8192bfa44aa561bcf2d8  parakeet-tdt-0.6b-v2/Preprocessor.mlmodelc/analytics/coremldata.bin
d88ea1fc349459c9e100d6a96688c5b29a1f0d865f544be103001724b986b6d6  parakeet-tdt-0.6b-v2/Preprocessor.mlmodelc/coremldata.bin
fb16c581ff5e1b962e7cb2181ed892cd32f9f84c12b6e80ff3e089f28e35bcbb  parakeet-tdt-0.6b-v2/Preprocessor.mlmodelc/metadata.json
3e06d16fd061294c8a75be68c43a3b1ed1f593d4a9c35249e9cdbccadc59721e  parakeet-tdt-0.6b-v2/Preprocessor.mlmodelc/model.mil
a5f7df6c7f47147ae9486fe18cc7792f9a44d093ec3c6a11e91ef2dc363c48dc  parakeet-tdt-0.6b-v2/Preprocessor.mlmodelc/weights/weight.bin
57019fe3c745772ca83a1b048a4bb951cd51329504ea33d4d83316b96e279a97  parakeet-tdt-0.6b-v2/parakeet_vocab.json
8067594eb3126ab8318af507f0c00cabfed40d5fedb8a0ee5075dd02e903d909  silero-vad/silero-vad-unified-256ms-v6.2.1.mlmodelc/analytics/coremldata.bin
7db35a4fd995222a7fb0129713473b15d1462572ab4a2e5e4d56bcaad9e40f41  silero-vad/silero-vad-unified-256ms-v6.2.1.mlmodelc/coremldata.bin
2740be542c611e1ba358e1849b4e265c65cdf0b17192767e1e5de86a31ac94d6  silero-vad/silero-vad-unified-256ms-v6.2.1.mlmodelc/metadata.json
c6a9d1bf22d413265da0a07a1d14151c3ea2fad296b3aa5859275b33ef1c3270  silero-vad/silero-vad-unified-256ms-v6.2.1.mlmodelc/model.mil
53ecc8b5081146140ab654c89109cf001f2183abddd7a2411c5081feeffff063  silero-vad/silero-vad-unified-256ms-v6.2.1.mlmodelc/weights/weight.bin
END
models=https://huggingface.co/FluidInference
while read -r sum file; do
  case $file in
    parakeet*) from=$models/parakeet-tdt-0.6b-v2-coreml/resolve/ee09c569f73759e6d44c9bd16766f477b2b36d39 ;;
    silero*) from=$models/silero-vad-coreml/resolve/b419383c55c110e2c9271fa6ee0ea83d03c70d96 ;;
  esac
  mkdir -p "$pack/$(dirname "$file")"
  curl -fsSL -o "$pack/$file" "$from/${file#*/}"
done <"$pack/files"
cd "$pack"
shasum -a 256 -c files
