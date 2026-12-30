# Ends when the talk is over. page.log has what was shown and asked meanwhile.
exec curl -sS --fail-with-body --unix-socket ~/.pa/tide.sock --data-binary "$TIDE_INSTRUCTION" http://page/
