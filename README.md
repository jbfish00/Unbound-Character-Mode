# Character Mode — Pokémon Unbound v2.1.1.1

<!-- player-docs:start -->
## Start here

- **[Player guide](docs/PLAYER_GUIDE.md)**: install or update, turn each feature on, and where to find everything in the game
- **[Everything that changed](docs/changes/README.md)** from the original hack: [moves](docs/changes/MOVES.md) · [abilities](docs/changes/ABILITIES.md) · [Pokémon](docs/changes/POKEMON.md) · [evolutions](docs/changes/EVOLUTIONS.md) · [TMs, tutors and egg moves](docs/changes/TMS_AND_EGG_MOVES.md)
- **Current release:** `unbound-character-mode.bps`; the patched ROM's sha1 is `296135138f7488ca19e2e1e01603f43f88e10526`. Build lines further down this page are a history of older releases.

<!-- player-docs:end -->

- **2026-12-26, your character everywhere:** riding, surfing, fishing, field moves, the Vs. Seeker, the battle back sprite with its throw, the trainer card, the town map, the Hall of Fame, the end credits and the start of an Elite Four battle now show your character, drawn in the game's own style (artists in `CREDITS.md`). A save from an older release works; nothing has to be chosen again.
- **2026-12-23, new and better character art:** every character you can pick now has a trainer picture and a walking sprite, and the weaker ones were redrawn or replaced (artists in `CREDITS.md`).

An opt-in game mode for [Pokémon Unbound](https://www.pokecommunity.com/threads/pok%C3%A9mon-unbound-completed.382178/)
(by Skeli789): at the start of a new game you pick one of **193 iconic Pokémon
characters** — protagonists, rivals, gym leaders, Elite Four, champions,
villains, and anime cast, Generations 1–8 — and play the whole game restricted
to that character's canon roster (Bulbapedia-documented teams, expanded to full
evolution families).

The character table holds 208 records; 15 are hidden from the select screen
because fewer than six of their Pokémon evolve fully in this game's dex, which
would make for a bare playthrough. Character ids are save data, so the hidden
ones keep their slots and the remaining numbers are unchanged — the numbered
list in `dist/CHARACTERS.md` simply skips them.

This is a binary ROM-hacking port of the "Character Mode" feature originally
built in source for Pokémon ROWE. Unbound has no public source, so the mode is
injected directly into the compiled ROM (via the CFRU engine's free space) and
distributed **as a patch only — never as a ROM**.

## ▶️ How to turn Character Mode on

> **Character Mode is opt-in. Nothing in the game changes until you do this —
> and unlike the other ports, you can only do it when starting a new game.**

1. **Start a new game.**
2. Answer Unbound's normal **difficulty / questionnaire** questions.
3. Immediately after those, an **extra question offers Character Mode.**
   Answering **No** leaves the game completely vanilla.
4. Answer **Yes**, then **enter your character's number** on the number-entry
   screen and confirm.

⚠️ **Unbound uses a NUMBER, not a name** — there is no code keyboard here.
📋 **Full list: [Character numbers](#character-numbers)** (193 selectable), also
in [`dist/CHARACTERS.md`](dist/CHARACTERS.md).

**You will know it worked:** a **"Play as {NAME}?"** confirmation with the
character's portrait beside it, then their signature starter.

⚠️ **Your choice is locked in for that save file.** There is no in-game code to
switch Character Mode off afterwards — start a new game to change or disable it.

---

## ▶️ Solo Mode (new, 2026-12-05)

Instead of a character, play with **one Pokémon**: on a new game, answer **No** to Character Mode, then **Yes** to
"Play Solo Mode instead?", and pick it by its national Pokédex number (forms in a second list). It joins at Lv. 5,
only its family can battle or gain EXP, every wild catch succeeds, and gifts go to the PC. Rules and details:
[`docs/SOLO_MODE.md`](docs/SOLO_MODE.md); every number and form: [`docs/SOLO_DEX.md`](docs/SOLO_DEX.md).

## What it does

- **New-game prompt** — right after Unbound's difficulty questionnaire, an extra
  question offers Character Mode. Enter your character's **number** (see
  [Character numbers](#character-numbers) below, or
  [`dist/CHARACTERS.md`](dist/CHARACTERS.md)), confirm, and it's locked in for
  that save. Answering "No" leaves the game completely vanilla.
- **Portrait at selection** — the character's 64x64 mugshot is drawn next to the
  "Play as {NAME}?" confirmation, so you see who you are picking before you commit.
- **Starter** replaced by your character's own signature starter.
- **Catching** — off-roster wild Pokémon can't be caught (the ball is dodged,
  like the game's no-catch zones).
- **Gifts** — off-roster scripted gifts are routed to your PC instead of your
  party, so nothing is ever lost and no event is blocked.
- **In-game trades** — every Borrius trade still completes; an off-roster
  incoming Pokémon is sent to your PC.
- **Wild encounters** — ~10% of wild encounters are replaced by a non-legendary
  member of your character's roster, level-matched to the area (all four
  random-table sites: grass/cave, surf, rock smash, every fishing tier).
- **Legendary encounters** — an independent ~1% roll offers a legendary from
  your character's roster, level-matched the same way. Filtered by the Pokédex
  so each is offered until caught; a roster that is *entirely* legendary keeps
  them repeatable, so those characters always have something to catch. 92 of
  the 193 selectable characters have at least one legendary. Per-character pools
  are in [`ENCOUNTERS.md`](ENCOUNTERS.md).

- **HMs** — any party Pokémon can use a field move (Cut, Fly, Surf, Strength,
  Rock Smash, Waterfall, Dive, Rock Climb, and Flash, which is TM70 here) once
  the HM is in your bag and you have its badge. It needn't know or be able to
  learn the move. Some rosters have no Surf learner at all (Brandon), the catch
  gate stops you catching one, and Unbound's own ADM is post-game. Only while
  Character Mode is on; Dig (a TM) is unchanged.
- **Lava** — surfing on magma no longer needs a Fire-type: HM03 Surf in your
  bag plus the Surf badge is enough, with any party Pokémon. A Fire-type still
  works as before. Only while Character Mode is on.

## Quality-of-life rules (added 2026-10)

While Character Mode is on:
- **Every on-roster Pokémon is caught at 100%**, with any ball. **Off-roster wild Pokémon cannot be caught at all**
  (the ball is dodged or bounces off with no shakes). Gifts, eggs and trades keep their PC routing.
- **TMs are reusable.** Native to Unbound.
- **Exp. Share, party-wide.** Native to Unbound: every new game starts with it on (Unbound's own new-game setup sets
  it), with Character Mode on or off. You can change it in Options > Exp. Gain; Character Mode never touches it.
  Proven live on a fresh new game with Character Mode declined (`tools/test_harness/run_expshare_test.sh`).
- **Battle animations off by default** (Character Mode on or off, 2026-10-28): a game with no save starts with battle
  animations off. Options turns them back on; an existing save keeps its own setting.
- **Instant HP bar** (every save, 2026-10-28; fixed 2026-11-14): the HP bar jumps straight to its new value in battle; a Pokémon with under 48 max HP no longer starts a battle with a nearly empty red bar.
- **EXP rate** (every save, Character Mode on or off, 2026-10-30): START, then **Extras** (the clipboard icon), then
  **Exp. Rate** picks how much EXP battles give: x0.5, x1, x1.5, x2 or x3. The cursor starts on the current rate; B
  keeps it. An older save starts at x1. With Character Mode off, Extras opens the rate list straight away.
- **Evolution items in every Mart** (Character Mode on): every Mart also sells the evolution items your character's
  roster needs. Unbound sells no Sun, Moon, Dusk, Dawn, Shiny or Ice Stone, Metal Coat or Metal Powder anywhere (Moon
  Stone and the Alolan stones are only rewards from NPCs who want a Pokémon the catch gate refuses), so without this
  126 of 193 characters could not fully evolve their roster (2026-10-24).
- **HMs** need no compatible Pokémon: with the HM in the bag and its badge, any party Pokémon uses the field move (all HMs, Flash, and lava Surf without a Fire-type).
- **Your character on every screen**: walking, running, riding, surfing, fishing, field moves and the Vs. Seeker on the map; back sprite and throw in battle; trainer card, town map, Hall of Fame, end credits and Elite Four picture (2026-12-26). Red, Leaf, Ethan and Lyra wear Unbound's own costumes there. Link play keeps the game's own hero.

## Seeing your roster in-game

The **START menu** has an **Extras** icon (a clipboard of Poké Balls) in every save.
Extras lists **Roster** (Character Mode on), **Exp. Rate**, and, once you have a Pokémon, **Heal party** (a free full heal, any time outside battle) and **PC** (the Pokémon storage system, anywhere; 2026-11-11). Roster shows a screen headed with
your character's name, listing their Pokémon one row per evolution family (the
first stage is shown, and the whole family counts), with the highlighted
Pokémon's icon in a box beside the list. Scroll with Up/Down; A or B closes it.

With Character Mode off and no Pokémon yet, Extras opens the EXP rate list at once (the only other change to
the START menu; the icon was the unused "Costume Box" slot).

## Installing

See [`dist/README.md`](dist/README.md) for the player-facing instructions.
In short: obtain a Pokémon FireRed (USA) ROM, apply Skeli's official Unbound
v2.1.1.1 patch, then apply [`dist/unbound-character-mode.bps`](dist/) with
[Flips](https://github.com/Alcaro/Flips) or any BPS patcher.

## Status

Feature-complete and packaged: enforcement (catch/gift/trade), organic new-game
opt-in, save persistence, and the character-select portrait are all injected and
live-tested. The remaining sprite work is art coverage, not mechanism: 157 of the
193 selectable characters have a portrait staged, the other 36 show the
confirmation on its own.

## Known limitations

- The starter scene's dialogue and preview sprite still show the original
  species; the Pokémon you actually receive (and its "received!" text) is your
  character's starter.
- **Your character's pictures:** all 193 selectable characters look like themselves
  on every screen (Red, Leaf, Ethan and Lyra wear Unbound's own costumes for them;
  the other 189 have pictures made for this project). Under water you see the
  submarine only, as in Unbound itself. Where the story puts the hero in a
  disguise, you still see your character. Most walking sprites have no running
  frames of their own, so running shows their walk cycle at running speed. No
  NPC's or opponent's sprite changes.
- If a character's roster can't catch a species required for a trade side quest,
  that reward may be unreachable — pick accordingly.

## Character numbers

Enter this number at the Character Mode prompt during a new game.
The same list, with roster sizes, ships in the patch as
[`dist/CHARACTERS.md`](dist/CHARACTERS.md).

Numbers are not contiguous: 15 of the 208 records are hidden because
fewer than six of their Pokémon fully evolve in this game's dex, and
the select screen re-asks on those numbers. The gaps are deliberate --
character ids are save data, so the hidden records keep their slots and
nothing is renumbered.

### Generation 1

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **1** | Red | Protagonist | Pikachu |
| **2** | Leaf | Protagonist | Eevee |
| **3** | Blue | Champion | Pidgey |
| **4** | Lance | Champion | Dratini |
| **5** | Lorelei | Elite Four | Lapras |
| **6** | Bruno | Elite Four | Machop |
| **7** | Agatha | Elite Four | Gastly |
| **8** | Koga | Elite Four | Koffing |
| **9** | Brock | Gym Leader | Onix |
| **10** | Misty | Gym Leader | Staryu |
| **11** | Lt. Surge | Gym Leader | Pikachu |
| **12** | Erika | Gym Leader | Oddish |
| **13** | Sabrina | Gym Leader | Abra |
| **14** | Blaine | Gym Leader | Growlithe |
| **15** | Giovanni | Villain | Rhyhorn |
| **16** | Ash | Anime | Pikachu |
| **17** | Gary | Anime | Squirtle |
| **18** | Ritchie | Anime | Pikachu |
| **20** | Jessie | Anime | Ekans |
| **21** | James | Anime | Koffing |
| **157** | Oak | Professor | Bulbasaur |

### Generation 2

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **22** | Ethan | Protagonist | Cyndaquil |
| **23** | Kris | Protagonist | Totodile |
| **24** | Lyra | Protagonist | Chikorita |
| **25** | Will | Elite Four | Natu |
| **26** | Karen | Elite Four | Eevee |
| **27** | Janine | Gym Leader | Spinarak |
| **28** | Falkner | Gym Leader | Hoothoot |
| **29** | Bugsy | Gym Leader | Scyther |
| **30** | Whitney | Gym Leader | Miltank |
| **31** | Morty | Gym Leader | Gastly |
| **32** | Chuck | Gym Leader | Poliwag |
| **33** | Jasmine | Gym Leader | Onix |
| **34** | Pryce | Gym Leader | Swinub |
| **35** | Clair | Gym Leader | Horsea |
| **36** | Silver | Rival | Totodile |
| **37** | Archer | Villain | Houndour |
| **38** | Ariana | Villain | Ekans |
| **158** | Elm | Professor | Chikorita |

### Generation 3

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **39** | Brendan | Protagonist | Treecko |
| **40** | May | Protagonist | Torchic |
| **41** | Steven | Champion | Beldum |
| **42** | Wallace | Champion | Feebas |
| **43** | Sidney | Elite Four | Absol |
| **44** | Phoebe | Elite Four | Duskull |
| **45** | Glacia | Elite Four | Spheal |
| **46** | Drake | Elite Four | Bagon |
| **47** | Roxanne | Gym Leader | Nosepass |
| **48** | Brawly | Gym Leader | Makuhita |
| **49** | Wattson | Gym Leader | Electrike |
| **50** | Flannery | Gym Leader | Torkoal |
| **51** | Norman | Gym Leader | Slakoth |
| **52** | Winona | Gym Leader | Swablu |
| **53** | Tate | Gym Leader | Solrock |
| **54** | Liza | Gym Leader | Lunatone |
| **55** | Juan | Gym Leader | Horsea |
| **56** | Wally | Rival | Ralts |
| **57** | Maxie | Villain | Numel |
| **58** | Archie | Villain | Carvanha |
| **159** | Birch | Professor | Magikarp |
| **170** | Anabel | Frontier Brain | Abra |
| **171** | Brandon | Frontier Brain | Nincada |
| **172** | Greta | Frontier Brain | Gastly |
| **173** | Lucy | Frontier Brain | Abra |
| **174** | Noland | Frontier Brain | Bulbasaur |
| **175** | Spenser | Frontier Brain | Bulbasaur |
| **176** | Tucker | Frontier Brain | Charmander |

### Generation 4

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **60** | Lucas | Protagonist | Turtwig |
| **61** | Dawn | Protagonist | Piplup |
| **62** | Cynthia | Champion | Gible |
| **63** | Aaron | Elite Four | Skorupi |
| **64** | Bertha | Elite Four | Hippopotas |
| **65** | Flint | Elite Four | Chimchar |
| **66** | Lucian | Elite Four | Bronzor |
| **67** | Roark | Gym Leader | Cranidos |
| **68** | Gardenia | Gym Leader | Budew |
| **69** | Maylene | Gym Leader | Riolu |
| **70** | Crasher Wake | Gym Leader | Buizel |
| **71** | Fantina | Gym Leader | Misdreavus |
| **72** | Byron | Gym Leader | Shieldon |
| **73** | Candice | Gym Leader | Snorunt |
| **74** | Volkner | Gym Leader | Shinx |
| **75** | Barry | Rival | Piplup |
| **76** | Cyrus | Villain | Sneasel |
| **77** | Mars | Villain | Glameow |
| **78** | Jupiter | Villain | Stunky |
| **79** | Saturn | Villain | Croagunk |
| **80** | Paul | Anime | Elekid |
| **81** | Zoey | Anime | Glameow |
| **82** | Nando | Anime | Budew |
| **160** | Rowan | Professor | Turtwig |
| **177** | Dahlia | Frontier Brain | Togepi |
| **178** | Darach | Frontier Brain | Houndour |
| **179** | Palmer | Frontier Brain | Rhyhorn |
| **205** | Thorton | Frontier Brain | Magnemite |
| **206** | Tobias | Anime | Latios |

### Generation 5

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **83** | Alder | Champion | Larvesta |
| **84** | Iris | Champion | Axew |
| **85** | Shauntal | Elite Four | Litwick |
| **86** | Marshal | Elite Four | Timburr |
| **87** | Grimsley | Elite Four | Pawniard |
| **88** | Caitlin | Elite Four | Gothita |
| **89** | Cilan | Gym Leader | Pansage |
| **90** | Chili | Gym Leader | Pansear |
| **91** | Cress | Gym Leader | Panpour |
| **92** | Lenora | Gym Leader | Patrat |
| **93** | Burgh | Gym Leader | Sewaddle |
| **94** | Elesa | Gym Leader | Blitzle |
| **95** | Clay | Gym Leader | Drilbur |
| **96** | Skyla | Gym Leader | Ducklett |
| **97** | Brycen | Gym Leader | Cubchoo |
| **98** | Drayden | Gym Leader | Axew |
| **99** | Cheren | Gym Leader | Lillipup |
| **100** | Roxie | Gym Leader | Venipede |
| **101** | Marlon | Gym Leader | Frillish |
| **102** | Bianca | Rival | Tepig |
| **103** | Hugh | Rival | Trapinch |
| **104** | N | Rival | Zorua |
| **105** | Ghetsis | Villain | Deino |
| **106** | Colress | Villain | Klink |
| **107** | Trip | Anime | Snivy |
| **161** | Juniper | Professor | Snivy |
| **193** | Ingo | Frontier Brain | Abra |

### Generation 6

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **108** | Diantha | Champion | Ralts |
| **109** | Malva | Elite Four | Fletchling |
| **110** | Siebold | Elite Four | Clauncher |
| **111** | Wikstrom | Elite Four | Honedge |
| **115** | Korrina | Gym Leader | Riolu |
| **116** | Ramos | Gym Leader | Skiddo |
| **117** | Clemont | Gym Leader | Helioptile |
| **118** | Valerie | Gym Leader | Eevee |
| **121** | Shauna | Rival | Chespin |
| **122** | Lysandre | Villain | Magikarp |
| **123** | Alain | Anime | Charmander |
| **124** | Sawyer | Anime | Treecko |
| **162** | Sycamore | Professor | Gible |

### Generation 7

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **125** | Kukui | Champion | Litten |
| **126** | Hau | Champion | Pichu |
| **127** | Molayne | Elite Four | Diglett |
| **128** | Kahili | Elite Four | Pikipek |
| **129** | Acerola | Elite Four | Sandygast |
| **130** | Olivia | Elite Four | Rockruff |
| **131** | Gladion | Rival | Type:　Null |
| **132** | Guzma | Villain | Wimpod |
| **133** | Plumeria | Villain | Salandit |
| **134** | Lusamine | Villain | Stufful |
| **135** | Lillie (anime) | Anime | Vulpix |
| **136** | Kiawe (anime) | Anime | Turtonator |
| **137** | Lana (anime) | Anime | Popplio |
| **138** | Mallow (anime) | Anime | Bounsweet |
| **164** | Samson Oak | Professor | Rattata |

### Generation 8

| # | Character | Role | Starter Pokemon |
|---|---|---|---|
| **140** | Leon | Champion | Charmander |
| **141** | Milo | Gym Leader | Gossifleur |
| **142** | Nessa | Gym Leader | Chewtle |
| **143** | Kabu | Gym Leader | Sizzlipede |
| **144** | Bea | Gym Leader | Machop |
| **145** | Allister | Gym Leader | Gastly |
| **149** | Piers | Gym Leader | Zigzagoon |
| **150** | Raihan | Gym Leader | Duraludon |
| **151** | Hop | Rival | Wooloo |
| **152** | Bede | Rival | Hatenna |
| **153** | Marnie | Rival | Morpeko |
| **154** | Rose | Villain | Cufant |
| **155** | Goh | Anime | Scorbunny |
| **156** | Chloe | Anime | Eevee |
| **168** | Cerise | Professor | Bulbasaur |
| **169** | Volo | Villain | Growlithe |
| **180** | Adaman | Rival | Eevee |
| **181** | Akari | Protagonist | Pichu |
| **182** | Beni | Villain | Magnemite |
| **183** | Brassius | Anime | Oddish |
| **184** | Calem | Anime | Charmander |
| **185** | Cogita | Other | Enamorus |
| **186** | Elio | Anime | Eevee |
| **187** | Gloria | Anime | Grookey |
| **188** | Hala | Anime | Mankey |
| **189** | Hapu | Anime | Diglett |
| **190** | Hassel | Anime | Dratini |
| **191** | Hilbert | Anime | Eevee |
| **192** | Hilda | Anime | Eevee |
| **194** | Irida | Rival | Eevee |
| **195** | Kamado | Villain | Geodude |
| **196** | Larry | Anime | Tauros |
| **197** | Nate | Anime | Growlithe |
| **198** | Nemona | Anime | Tauros |
| **199** | Penny | Anime | Eevee |
| **200** | Rei | Protagonist | Cyndaquil |
| **201** | Rika | Anime | Diglett |
| **202** | Rosa | Anime | Delibird |
| **203** | Selene | Anime | Scyther |
| **204** | Serena | Anime | Eevee |
| **207** | Victor | Anime | Grookey |
| **208** | Zisu | Galaxy | Ponyta |

## Credits

Pokémon Unbound by Skeli789 and team. Complete FireRed Upgrade (CFRU) engine by
Skeli789 et al. Character rosters compiled from Bulbapedia. This is a fan-made,
non-profit patch.

## Starter kit (2026-11-07)
Every new game (Character Mode on or off) starts with the Running Shoes, the Shiny Charm and the Oval Charm. The Motorcycle is not given early: Unbound hands it out in a story scene that would otherwise be skipped. Build 2026-11-07: `build/unbound-cm.gba` sha1 `1aed96eecc49703ff96e5f84fafd20e148d91eb4`, `build/unbound-cm.bps` sha1 `ff1bdf35b10911b8cbb040189047894db2556721` (round trip checked). The kit comes with a new game only; an existing save keeps what it has. On My Boy!, keep the old ROM and save, and load the new ROM under the same file name so the `.sav` carries over.

## Wild-intro roster hint (2026-11-08)
With Character Mode on, a wild Pokémon off your character's roster says so in its intro ("A wild X appeared! / It is not on your roster."), so you know before you throw a ball that it can't be caught. On-roster Pokémon still say "destined for <NAME>!". Build 2026-11-08: `build/unbound-cm.gba` sha1 `a518cfeac72475d94005abaea22998e5ba81c404`, `build/unbound-cm.bps` sha1 `1fbe4f2494cbaca6b83dafc8b4f95d675fed2408` (round trip checked). Save-compatible: on My Boy!, keep the old ROM and save, and load the new ROM under the same file name so the `.sav` carries over.

### Fix: instant HP bar drew low-max-HP bars red (2026-11-14)
The 2026-10-28 instant HP bar drew any Pokémon with under 48 max HP (most early-game Pokémon) as a nearly empty red bar at the start of a battle, and after every hit. The bar is now drawn at its real value and is still instant. Build 2026-11-14: `build/unbound-cm.gba` sha1 `14397f042d793820881ad585c5e2e50b5f902133`, `build/unbound-cm.bps` sha1 `ca03b08318276b83dc01fdca8b4fcbc8bf10190d` (round trip checked; differs from the old patch in 5 bytes). Save-compatible: on My Boy!, keep the old ROM and save, and load the new ROM under the same file name so the `.sav` carries over.

### Roster change: the Pokémon Stadium games no longer count (2026-11-21)
A Pokémon that a character used only in *Pokémon Stadium* or *Pokémon Stadium 2* is no longer on that character's
roster. Anything they also have in a main-series game, the anime or the manga stays, and a whole evolution family stays
if any member does. 28 characters lose 171 families in all (Kanto and Johto gym leaders, the Elite Four, the rivals and
Team Rocket's executives). No character drops below the six-fully-evolved threshold here. The roster docs now show Eevee's evolutions as one "Eevee (any evolution)" entry; all of
them are still allowed in the game. Build 2026-11-21: `build/unbound-cm.gba` sha1 `4365099844744b9c1cae60b2e2684a3f50cab118`, `build/unbound-cm.bps` sha1 `1f938b4e0793f0ebd281765f59649893ab1068fb` (round trip checked; verify 125, verify_docs, every checker, negative test, guard and live layer pass).

Moves (2026-11-23): every move uses its best official version: the highest power, accuracy, PP, effect chance and priority any Pokémon game gave it (spin-offs such as Let's Go, Legends and Champions included), and its latest type (463 values raised, e.g. Fire Punch effect chance 10 -> 30; Comet Punch power 18 -> 30; Hydro Pump accuracy 80 -> 85; Roar priority -6 -> 0). Hack-specific values were never lowered. Moves also lose the Protect / Magic Coat / Snatch / Mirror Move flags that any generation dropped (for example Roar and Whirlwind go through Protect, Taunt can't be bounced or copied), and Surf hits only the foes. Critical hits (2026-11-24): the 23 moves here that any game gave a high critical-hit ratio (Slash, Razor Leaf, Crabhammer, Cross Chop, Night Slash, Stone Edge and the rest) get +2 critical-hit stages; the game's other high-crit moves keep +1. Build 2026-11-24: `build/unbound-cm.gba` sha1 `b2ff57a88ca005406fba7e86710efbf4e11085d4`, `build/unbound-cm.bps` sha1 `c9efec8031864fc1884db868dba54b328f9d78ba` (round trip checked; full suite incl. the crit live layer). Save-compatible: on My Boy!, keep the old ROM and save, and load the new ROM under the same file name so the `.sav` carries over.

Move and ability behaviour (2026-11-26): Double-Edge's recoil is 1/4; Astonish, Extrasensory, Needle Arm and Phantom Force never miss and do double damage against a Minimized target; sound moves no longer go through a Substitute; Protect, Detect and Endure keep a 1/8 chance from the fourth use in a row on (1, 1/2, 1/4, 1/8); Parental Bond's second hit does 50%; High Jump Kick and Jump Kick crash for 1 HP; Intimidate is no longer blocked by Inner Focus, Own Tempo, Oblivious or Scrappy; Heal Bell cures Soundproof Pokémon; Rest works under Leaf Guard in sun; Parting Shot always switches; Destiny Bond can be used twice in a row; Disguise costs no HP. Already that way here: contact abilities 1 time in 3, Aerilate/Pixilate/Refrigerate 1.3x, Transistor 1.5x, Gale Wings at any HP, Payback doubling on a switch-in, Protean and Libero on every move. Build 2026-11-26: `build/unbound-cm.gba` sha1 `584287cffb6ab33d53edbf8582eae5e1ff142b49`, `build/unbound-cm.bps` sha1 `9cc55662fb59e528372cfdd2241dab6060683b31` (round trip checked; full suite green incl. the new `tools/tests/check_behaviour.py`, except run_trade_test's T2a, the known input-sampling flake that fails on the unchanged control build too). Save-compatible: on My Boy!, keep the old ROM and save, and load the new ROM under the same file name so the `.sav` carries over.

Pokémon Legacy balance pass (2026-11-28): moves, base stats, abilities, learnsets and evolutions follow the Pokémon Legacy rebalance (pokemonlegacy.com), stacked on the best-version values above and never lowering what Unbound already gives: 227 move values, 648 base stats, 199 ability slots, 3,201 learnset moves added and 3,219 learned earlier, 42 evolutions at a lower level and 20 new evolution routes. Not written: Vital Spirit for the Elekid / Magby lines and Solid Rock for Regirock / Druddigon (Unbound can't give a species those abilities). Full list: [`docs/changes/`](docs/changes/README.md). Build 2026-11-28: `build/unbound-cm.gba` sha1 `6094cb7a343da4808f25fd95030292a6d501b8cf`, `build/unbound-cm.bps` sha1 `963314344c539fe88347f66594395894000e4269` (round trip checked; full suite pass except the known run_trade_test T2a flake, which fails on the unchanged control too). Save-compatible: keep your `.sav` and load the new ROM under the same file name.

Pokémon Legacy TM / tutor compatibility and egg moves (2026-11-29): Legacy's extra TM, HM and tutor compatibility is added (907 new species/move pairs, only for TMs / HMs / tutors Unbound has), plus 1,830 Legacy egg moves (breeding and the move relearner). Nothing is removed. Build 2026-11-29: `build/unbound-cm.gba` sha1 `27036220ce77334b6d622718345d6b9534074366`, `build/unbound-cm.bps` sha1 `70bead76c2d0…` (round trip checked; full suite pass, run_trade_test passed on rerun). Save-compatible.

Move and ability behaviour, rounds 3-5 (2026-12-11 / 2026-12-21): the full, current list is in [`docs/changes/`](docs/changes/README.md). New in round 5: Magic Guard, Thrash, Brick Break, Explosion / Self-Destruct against a Substitute, Illuminate, and Arena Trap / Magnet Pull / Shadow Tag (Ghost types and Shadow Tag holders are trapped too, switching and running). Flail / Reversal use Unbound's own HP steps again. Fixed: the Move Maniac in Crater Town and his older brother at the Battle Frontier teach moves again, free; since 2026-10-17 talking to them ended without a lesson. Build 2026-12-21: `build/unbound-cm.gba` sha1 `b4292393e3b0415753cf0df70c98edf227967016`, `build/unbound-cm.bps` sha1 `60d4951fe464669073e33b62fdf8fc14eddaf69d` (round trip checked; build, verify and full suite pass: 55 steps). Save-compatible: keep your `.sav` and load the new ROM under the same file name.
