mkdir -p ~/Downloads
# The dock's globe opens Chrome, and looks like it.
xfconf-query -c xfce4-panel -p /plugins/plugin-19/items -a -t string -s google-chrome.desktop
