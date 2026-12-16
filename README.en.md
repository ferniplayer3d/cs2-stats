# CS2 STATS 1.3

🇪🇸 **[Versión en español](README.md)**

A Windows desktop app that computes your Counter-Strike 2 stats **on your own PC**: live data while you
play, demo analysis, 2D replays, video clips, lineups, your csstats.gg history, a 3D skin viewer and
mini-games. The interface is available in **English and Spanish**.

Your data stays on your PC (`%LOCALAPPDATA%\CS2 STATS (datos)`): nothing is uploaded to any server, and
it is kept when you update or uninstall the app.

> **Official version:** the only official source of CS2 STATS is
> [github.com/ferniplayer3d/cs2-stats](https://github.com/ferniplayer3d/cs2-stats). Download it only from
> here: copies published anywhere else are not official, and only this one receives the updates signed by
> the author.

![CS2 STATS overview](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/01-estadisticas.png)

![A 2D clip of a multi-kill made by the app](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/clip-2d.gif)

| | |
|---|---|
| ![Play style and pros](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/19-estilo-y-pros.png) **Play style** against the pros | ![Play finder](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/20-buscador-de-jugadas.png) **Play finder** |
| ![Your year in CS2](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/21-tu-ano-en-cs2.png) **Your year in CS2** | ![Whiteboard](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/22-pizarra-replay.png) **Whiteboard** in the 2D replay |
| ![2D replay](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/04-replay-2d.png) **2D replay** of every round | ![Post-match report](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/05-analisis-post-partida.png) **Post-match report** |
| ![3D skin viewer](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/13-visor-3d.png) **3D skin viewer** with CS2's shader | ![Clips](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/10-clips.png) **Clips** of your plays |
| ![Maps with callouts](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/23-mapas-callouts.png) **Maps** with the name of every area | ![Where you die](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/24-donde-te-matan.png) **Where you die**, to practise it against a bot |
| ![Binds](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/25-binds.png) **Binds** on your keyboard and mouse | ![Crosshairs](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/26-miras.png) **Crosshairs**: yours, your lobbies' and the pros' |
| ![Live](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/27-en-vivo.png) **Live**, with the suggested loadout | ![Appearance](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/28-apariencia.png) **Appearance**: themes, streamer mode and more |
| ![On your phone](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/29-ver-en-el-movil.png) **On your phone**, also away from home | ![Win probability](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/06-probabilidad-de-victoria.png) **Win probability** in every round |

The screenshots show the interface in Spanish; switch to English in ⚙ Settings → Experience → Language.

### New in 1.3
- **New post-match report** in the style of Leetify, Scope.gg and HLTV: trades, isolated deaths, flashes
  that lead to kills, unused grenades… compared with your average, the match and your Premier bracket,
  with tips and the rounds to watch them in the replay.
- **Revised Rating 3.0** following HLTV's rebalance, and an **estimated rating without a demo** (≈) for
  csstats, FACEIT and live matches. Premier forecast with an error margin, vetoes by rounds and
  Leetify-style aim (counter-strafing, time to damage, crosshair on appearance).
- **Play finder:** any play from your demos (yours, a teammate's or an opponent's) by type (ace, clutch,
  ninja defuse, through smoke, eco win…), weapon, side and economy. Open it in the replay, turn it into a
  2D or 3D clip, or pick several for a montage.
- **Play style and pros:** 14 traits measured the same way for you and for the pros in the HLTV demos you
  add, your role (AWPer, entry, lurker, support…) and the pros who play most like you.
- **Maps with callouts:** the places of 13 maps taken from CS2 itself, how you do in each one, a mode to
  learn them, and **"Where you die"**, with the console line to practise that death against a bot.
- **Binds:** your keyboard and mouse with the binds you have in CS2, buys with prices, a warning about
  what Valve blocks in official matches and the line ready to paste into the console.
- **Crosshairs from your demos:** yours and how you did with each one, your teammates', opponents' and
  pros', plus a code tester.
- **Live:** a suggested loadout with the buy-menu icons and the money you'll have if you win or lose;
  Discord status while you play.
- **Ban tracker:** tells you if someone you played with gets banned later. **Veto scouting:** your FACEIT
  opponents' maps before the veto and a Premier plan with your group.
- **View on your phone** without a QR code (short address and PIN), away from home with Tailscale and
  with the PC off: the phone keeps the last things you saw.
- **Your year in CS2:** a "Wrapped"-style recap in slides (matches, hours, Premier, maps, streaks,
  nemesis, best play…) with a shareable card and a montage of the year.
- **2D replay:** a whiteboard with arrows, circles, strokes and notes per round (they show in 2D clips),
  live win probability and the place name of each player.
- **Automatic montages** of your last match, week, month or year, and **Discord sharing** of clips,
  cards and match summaries through a webhook (only when you ask for it).
- **Your own look:** 9 themes and custom ones, colours, font, background, colour-blind friendly colours
  and **streamer mode** (aliases for other players). Animated numbers, charts and cards.
- **3D clips** with the same list as 2D clips (the demo is downloaded again from Valve if it's gone),
  automatic cuts between kills and no X-ray. **3D viewer:** newer skins show their real colours.
- **Export** matches, scoreboards, rounds, weapons, plays and inventory to Excel, CSV or JSON.

### New in 1.2
- **3D skin viewer** with CS2's real shader, your Steam inventory, stickers, charms, StatTrak and an
  approximate price.
- **FACEIT:** your matches and profile, plus your opponents' level and history.
- **Levels, prestige and achievements** with XP from every match.
- **Analysis:** your level against every rank, aim and speed, impact zones, man advantage, mistakes per
  round, training plan and round-by-round economy.
- **Separate Steam accounts**, each with its own stats.
- **Clips:** vertical 9:16 3D clips, highlight alerts after each match, captions and background music.
- **OBS overlay**, weekly challenges and "Your month in CS2".

---

## Install and update
- **Install:** download `CS2-STATS-instalador-….exe` from the
  [latest release](https://github.com/ferniplayer3d/cs2-stats/releases/latest) (under "Assets") and run
  it. It includes everything it needs: no Python or anything else to install.
- **Update:** the app tells you when a new version is out. Click "Update now": it downloads the update,
  checks its digital signature and restarts with the new version.
- Closing the window sends it to the system tray (next to the clock). To quit completely, use "Exit" in
  the tray menu.
- **3D clips** also need OBS Studio.

### "Windows protected your PC" (SmartScreen)
The first time you run the installer, Windows may show that blue warning. It appears for programs that
still have few downloads or that don't carry a paid code-signing certificate; it does not mean the file is
infected. To continue: **"More info" → "Run anyway"**. If you want to check it first:
- Download it only from [Releases](https://github.com/ferniplayer3d/cs2-stats/releases/latest) in this
  repository.
- Upload it to [VirusTotal](https://www.virustotal.com/) to see the results of dozens of antivirus
  engines.
- Updates installed from inside the app are signed by the author, and the app rejects any file without
  that signature.

## Safety (VAC)
The app **never touches CS2's memory or game files**, never simulates clicks or key presses in the game
and never asks for your Steam password. It only uses what Valve provides for this: Game State Integration
(an official config file), the demos of your matches and Steam's public APIs.

---

## Everything the app includes

### First steps: it sets itself up
- **CS2 folder:** found automatically on every PC, even when Steam is not in its usual folder.
- **Steam accounts:** detects the accounts that have signed in to Steam on the PC; you can hide the ones
  that aren't yours.
- **Demo folders:** the app's own folder and CS2's `replays` folder, with nothing to configure.
- **Save folders:** you choose them the first time you save a clip, a PNG card, an export or a backup.
- **Languages:** English and Spanish (⚙ Settings → Experience → Language).

### Where the data comes from
- **Live (GSI):** the app installs CS2's Game State Integration config. With the app open, every match is
  saved automatically: K/D/A, MVPs, HS, rounds, your position, where you kill and where you die.
- **Live players:** in the first minutes of each match the app recognises the other players (from Steam's
  "recently played with" list) and shows their profiles and a cheating-suspicion index (VAC bans, account
  age and Leetify's public data; a hint, not proof).
- **Demos:** new demos in CS2's `replays` folder and in the app's folder are imported automatically, or
  use "Import .dem". Demos give the full scoreboard, ADR, KAST, rating 3.0, opening duels, multi-kills,
  utility damage, flashes, kills per weapon and your Premier rating before and after.
- **Automatic demo download:** with Steam open and CS2 closed, the app asks Valve for your recent matches
  (using your Steam session, no password) and downloads, imports and analyses the missing ones.
- **csstats.gg history:** save your csstats.gg profile from the browser and import it; all your older
  matches are added without duplicates.

### Stats
- **Summary** with your averages and trend, **rating 3.0 per match** (revised after HLTV's rebalance;
  without a demo it's estimated from the scoreboard and marked "≈"), Premier forecast with its margin.
- **Ban tracker:** watches the players from your matches and tells you if they get banned later.
- **Maps** by side, recommended **map vetoes**, **kills per weapon**, **compare periods**, **frequent
  teammates**.
- **Matches:** full list; each one opens the 10-player scoreboard and all its details.
- **Heatmaps and aim:** kills, deaths and utility on the official radar; aim of all 10 players.
- **Steam inventory** value in euros with CSFloat prices.

### Analysis
- **Post-match report:** a verdict, six graded areas and a focus for your next match. Each metric
  (trades, isolated deaths, useful flashes, unused grenades, opening duels, clutches…) is compared with
  your average, the match and your Premier bracket, and each tip links to its rounds in the replay. With
  **win probability per round** to see which plays changed it.
- **Highlights:** your aces, clutches, multi-kills and standout plays.
- **Play finder:** filter every play in your demos (yours, your teammates' or your opponents') by type,
  detail, weapon, side, economy and result; open it in the replay following that player, or make a 2D or
  3D clip, or a montage of several.
- **Play style and pros:** first duel, AWP, trades, flashes, utility, playing alone, clutches, survival,
  first-bullet accuracy, reaction time… as percentiles against the pros from the HLTV demos you drop in
  `demos\pro`; your role and the 5 pros with the closest style.
- **Grenades, your level against each Premier rank, aim and speed, impact zones, man advantage, mistakes
  per round, weekly training plan and round-by-round economy.**

### 2D replay
A round-by-round replay of every demo, kept even if you delete the demo: positions and view direction of
all 10 players at 60 fps, health, armour, money, weapons, grenades with trajectories, smokes, fires,
flashes, the bomb, kill feed, shots and a timeline. Speed from 0.25× to 8×, zoom, follow a player and
keyboard shortcuts.

**Whiteboard:** pen, arrow, circle and text notes in 5 colours (shortcuts D, F, C, T and Ctrl+Z). Notes
appear at their moment in the round and are marked on the timeline; everything is saved per round and
shows up in 2D clips and in the play finder with the "Has your note" filter.

### Clips
- **2D clips:** videos of your best plays on the radar, 16:9 or 9:16 (for phones), up to 4K, encoded on
  your graphics card (NVENC), with an intro, a card for each play and slow motion on your kills.
- **3D clips:** records your plays inside CS2 itself (replay mode) with OBS Studio, automatically.
- **Automatic montages:** your best plays of the last match, week, month or year in one video, in the
  order they happened.
- **Discord:** with your channel's webhook (⚙ Settings → Discord) a "Send to Discord" button appears on
  clips, cards and matches; videos over 10 MB are compressed automatically. Optionally, a summary of each
  new match when it ends. Nothing is ever sent unless you turn it on.
- **PNG cards** of your matches to share.

### Levels and achievements
Levels and prestige with XP from every match, achievements, weekly challenges, "Your month in CS2" and
**"Your year in CS2"**: a slide recap with your matches, hours, Premier, maps, streaks, teammate, nemesis,
best match and best play, plus a shareable card (announced in December and January).

### Export your data
⚙ Settings → Export data: matches, the 10-player scoreboard, rounds, weapons, plays and inventory as
**Excel (.xlsx)**, **CSV** or **JSON**, everything or only what the current filters show.

### Maps, binds and crosshairs
- **Callouts** of 13 maps taken from CS2 itself, your kills and deaths per place and a mode to learn them.
- **Where you die:** your deaths by spot, with the console line to practise them against a bot.
- **Binds:** keyboard and mouse with your binds read from CS2, buys with real prices, a warning about
  what Valve blocks in official matches and the line ready to paste into the console. The app only reads
  your CS2 files; it never changes them.
- **Crosshairs:** the crosshair codes from your demos, how you did with each one, and a code tester.

### View on your phone
- Open the app in your phone's browser with a short address and a PIN (or the QR code).
- **Away from home** with Tailscale, if you have it on your PC.
- **With the PC off:** the phone keeps the last things you saw. For that the app makes its own
  certificate, which only works on your home network.

### More
- **FACEIT** matches and profile with its official API, and **veto scouting**: your opponents' maps
  before the veto and a Premier plan with your group.
- **3D skin viewer** with CS2's real shader, stickers, charms, StatTrak, your inventory and first-person
  inspect.
- **Lineups** library per map with screenshots from CS2.
- **Case Clicker** mini-game with the 42 real CS2 weapon cases.
- **News:** your CS2 version, Valve's patch notes and the skin market cap.
- **Live:** a suggested loadout with the buy-menu icons, the money you'll have if you win or lose and
  Discord status while you play.
- **Your own look:** 9 themes and custom ones, colours, font, colour-blind friendly colours, animations
  and **streamer mode** (aliases for other players, blurred avatars).
- **Launch with CS2**, movable panels, **OBS overlay** and **signed automatic updates**.

---

## License
© 2026 FerniPlayer. **All rights reserved.** You may download CS2 STATS from the official source and use
it for free for personal use, but you may not copy, modify, redistribute or present it as your own without
permission. Full terms in [LICENSE](LICENSE).

Third-party components (FFmpeg, Python and its libraries, Tauri, CSGO-API data…) follow their own
licences: see [AVISOS-DE-TERCEROS.md](AVISOS-DE-TERCEROS.md).

**CS2 STATS is an unofficial project and is not affiliated with Valve Corporation.** Counter-Strike,
Counter-Strike 2, CS2 and Steam are trademarks of Valve Corporation.

## Feedback
Something broken, an idea, or just your opinion? Open a form (you need a free GitHub account):
- 🐞 **[Something doesn't work](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=error.yml)**
- 💡 **[Suggestion or idea](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=sugerencia.yml)**
- 💬 **[General opinion](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=opinion.yml)**

What you write is public: never paste your Steam Web API key, authentication code or passwords.
