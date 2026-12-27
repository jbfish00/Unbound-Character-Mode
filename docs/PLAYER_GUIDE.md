# Pokémon Unbound with Character Mode: player guide

This patch adds Character Mode, Solo Mode, quality-of-life features and a move and Pokémon rebalance to Pokémon Unbound
2.1.1.1 (a FireRed hack).

## Quick reference

| I want to... | Do this |
|---|---|
| Turn on Character Mode | New game: after the difficulty questions, answer Yes and enter your character's number |
| Play Solo Mode | New game: answer No to Character Mode, then Yes to "Play Solo Mode instead?" |
| See my roster | START > Extras > Roster |
| Heal anywhere | START > Extras > Heal party |
| Open the PC anywhere | START > Extras > PC |
| Change the EXP rate | START > Extras > Exp. Rate (x0.5, x1, x1.5, x2, x3) |
| Change how EXP is shared | Options > Exp. Gain |
| Teach an egg move | The Move Maniac's little sister, in his house in Crater Town (also at the Battle Frontier), free |
| Relearn a level-up move | The Move Maniac, a house in Crater Town, free |
| Find a move tutor | See the tutor table below; the lessons are free |
| Evolve a trade Pokémon alone | Use a Link Stone (Dehara Department Store), or level it up: see below |
| Buy evolution items | Any Mart, with Character Mode on. Otherwise the stone counter in the Dehara Department Store |
| Use HMs without teaching them | With Character Mode on: have the HM and its badge |
| Turn battle animations back on | START > Options |

## Install and update

You need **Pokémon Unbound 2.1.1.1** (sha1 `b4776b82a4c7915d0fadeaa27e013523f99dfd94`, crc32 `4b3d4957`). To make it, apply
the official Unbound 2.1.1.1 patch to a Pokémon FireRed (USA) ROM. Only the patch is shared, never the ROM.

1. Get the patch file `unbound-character-mode.bps`.
2. Apply it to the Unbound ROM with Flips or any BPS patcher.
3. Load the patched ROM in your emulator.

**Updating an existing save**

1. In the old game, use START > Save. An emulator savestate does not carry over to a new version, only the in-game save does.
2. Keep the old ROM and its `.sav` file as a backup.
3. Copy the `.sav` next to the new ROM and give it the new ROM's file name (`newgame.gba` needs `newgame.sav`).
4. Open the new ROM and choose Continue.

Character Mode, Solo Mode and the starter kit (shoes, charms) need a new game.

## Three ways to play

### Character Mode

1. Start a new game and answer Unbound's difficulty questions.
2. Answer Yes when the game offers Character Mode.
3. Enter your character's **number**, not a name. All 193 are listed in `dist/CHARACTERS.md`.
4. Confirm at "Play as ...?". Your starter will be that character's signature Pokémon.

You can then only catch and keep Pokémon from that character's roster. Whole evolution families count. The choice is final for
the save.

### Solo Mode

Answer **No** to Character Mode, then **Yes** to "Play Solo Mode instead?". Pick one Pokémon by its national Pokédex number
(Pikachu is 25). It joins you at Lv. 5, and the starter you choose later goes to the PC.

| Key | Number picker |
|---|---|
| Up / Down | next / previous number |
| Right / Left | 10 forward / back |
| R / L | 100 forward / back |
| A | choose; a Pokémon with several forms opens a form list |
| B | cancel |

- Only that Pokémon's family (every evolution, pre-evolution and form) can battle. Others may travel with you, but they
  are never sent out and gain no EXP. If the whole family faints, you black out.
- Every wild catch succeeds, any species, any ball. Gifts, eggs and traded Pokémon go to the PC (you can take them out).
- A trainer's double battle is fought with one Pokémon if only one family member can fight. Two trainers at once become a
  1-against-2 battle.
- The Safari Zone, link battles and the Battle Frontier-style facilities use your whole party.
- Choosing Solo Mode turns Unbound's species randomizer off.

### Neither

Answer No to both questions. You get Unbound with the changes in the next section and no roster or catch rules.

## Changes in every save

- **New games** start with the Running Shoes, Shiny Charm and Oval Charm. The Motorcycle still comes from the story.
- **Extras** on the START menu (the clipboard icon): free healing outside battle, the PC anywhere, and the EXP rate.
- **Move tutors and the egg-move teacher are free.** Tutors that asked for shards or Battle Points no longer take them.
- **HP bars** jump to the new value at once. Battle animations are off when no save exists yet; Options turns them on.
- **Moves**: power, accuracy, PP, added-effect chance and priority were raised to the best value any official game gave
  them, never lowered. 23 classic high-critical moves (Slash, Stone Edge, Night Slash and so on) crit more often.
- **Pokémon**: many base stats, abilities and level-up moves follow the Pokémon Legacy rebalance, on top of what the game
  already had.
- **Evolutions**: 42 happen at a lower level, and 20 new routes were added.
- **TMs, tutors and breeding**: 907 new TM, HM and tutor lessons and 1,830 new egg moves. Nothing was taken away.
- Many moves and abilities work differently: see the change lists at the end.

Unbound already had reusable TMs and a party-wide Exp. Share. Both still work the same way.

## Changes only with Character Mode on

- **On-roster Pokémon are always caught**, with any ball. Off-roster ones dodge every ball.
- The battle intro tells you which is which: "destined for" your character, or "It is not on your roster."
- **Off-roster gifts, hatched eggs and traded Pokémon go to the PC.** Every in-game trade can still be completed.
- **10% of wild encounters** are a Pokémon from your roster, at the area's level and the right evolution stage.
- **1% of wild encounters** are a legendary from your roster, if it has one, until you catch it.
- **Every Mart sells the evolution items your roster needs.** Unbound's own Marts don't sell Sun, Moon, Dusk, Dawn, Shiny or
  Ice Stones, Metal Coats or Metal Powder.
- **HMs** (and Flash, which is TM70 here) work with any party Pokémon once you have the item and the badge.
- **Surfing on lava** needs only the Surf HM and badge, not a Fire type.
- **You look like your character** while walking and running.

## Getting the most out of it

**Free move tutors that used to charge**

| Where | Moves |
|---|---|
| Dehara City, a house | Thunder Punch |
| Blizzard City | Ice Punch |
| Tarmigan Town, a house | Fire Punch |
| Vivill Town | Seed Bomb |
| Magnolia Fields | High Horsepower |
| Route 9 | Hex |
| Seaport City and the Battle Frontier | the tutors that charged Battle Points |

- **Egg moves**: 1,830 were added. Take a Pokémon to the little sister in the Crater Town house to learn them without
  breeding. She may still mention a price, but takes nothing.
- **Trade evolutions**: Kadabra and Haunter evolve at Lv. 42, Machoke and Graveler at Lv. 38, Boldore and Gurdurr at Lv. 40.
  The Link Stone works too.
- **Dehara Department Store** sells Fire, Water, Thunder and Leaf Stones and the Link Stone. With Character Mode on you
  can get what your roster needs at the first Mart you visit.
- **TMs are never used up**, so teach them freely.
- **Building a roster team**: walk in any grass, cave or water and wait for the 10% roll. Before you throw a ball, read the
  intro. Your character's list of possible encounters is in `ENCOUNTERS.md`.

## Good to know

- Character numbers have gaps. 15 characters are left out because too few of their Pokémon evolve fully in this game.
- The starter scene still shows Unbound's own Pokémon. The one you receive is your character's.
- **You look like your character in everything you do:** walking, running, riding, surfing, fishing, using a field move or
  the Vs. Seeker, and in battle, where your character throws the ball. The trainer card, the town map, the Hall of Fame, the
  end credits and the start of an Elite Four battle show your character too. In link battles and on link trainer cards you are
  the normal hero.
- If your roster lacks a Pokémon that a side quest asks for, you may not be able to finish that quest.
- In Solo Mode, Marts don't add evolution items and HMs follow Unbound's own rules.

## Full change lists

| What changed | Contents |
|---|---|
| [Moves](changes/MOVES.md) | 454 moves with new power, accuracy, PP, effect chance, priority or type; 33 that work differently; high-critical moves |
| [Abilities](changes/ABILITIES.md) | 12 abilities that work differently; 140 Pokémon with new abilities |
| [Pokémon](changes/POKEMON.md) | everything new per Pokémon, in one entry each (724 Pokémon) |
| [Evolutions](changes/EVOLUTIONS.md) | 20 new ways to evolve, 42 earlier evolution levels |
| [TMs, tutors and egg moves](changes/TMS_AND_EGG_MOVES.md) | 907 new TM / tutor pairings, 1830 new egg moves |
