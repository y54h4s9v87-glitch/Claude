# Bot Roll Call: customer page

A one-page site for Bot Roll Call. A 3D line of robots answers a roll call, one doesn't, and visitors can put their own agents' names in the line. This folder holds only the page, not the Mac app.

Open it locally (it needs a web server, because it uses JavaScript modules):

```bash
python3 -m http.server 8099 --directory bot-roll-call/site
```

Then go to http://127.0.0.1:8099.

- `site/index.html`: the words and the price
- `site/main.js`: the sample team, the roll call, the voice and sounds
- `site/stage.js`: the 3D robots and lights
- `site/vendor/`: three.js 0.187.0 and two of its add-ons (MIT, license included). The two `three.*.min.js` files were minified from the npm package with esbuild, and the add-ons import three.js by its file path, so the page also works where inline scripts are blocked.

The page makes no requests to other sites. Names a visitor types are saved only in their own browser. All agent reports on it are made up, and it says so.

## Online

`.github/workflows/bot-roll-call-page.yml` puts `site/` on GitHub Pages each time a change to it reaches the default branch. It needs Settings > Pages > Source set to "GitHub Actions" once.
