# Mac applications

Applications the desktops of tasks on a Mac use and tide does not bring, each a folder with a card
(`app.yaml`) and a script that installs it. `tide setup --env mac --rebuild-base --app FOLDER` puts one on the
image that all products start from; make the products' images anew after it, with `--agent NAME --rebuild`. A
task whose desktop names one the image lacks is refused in a line before anything starts.

- `apps/mock-wechat/`: WeChat, a messenger of our own without a network. The desktop `everyday`
  (`tide/desktops/everyday/`) shows it.

[Test finished products](../docs/direct.md) explains the rest.
