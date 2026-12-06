# Solo Mode (2026-12-05)

A third way to play beside Character Mode and the plain game. Pick **one Pokémon by its national Pokédex
number**, get it at **Lv. 5**, and only that Pokémon's family may battle. Rulings:
`Character Hacks/game_plans/SOLO_MODE_PLAN.md` section 0. Every number and form: [`SOLO_DEX.md`](SOLO_DEX.md)
(generated at build time). Ported from Radical Red's Solo Mode (same engine, CFRU).

## How to play

Start a new game. After the difficulty questions the game asks whether to enable Character Mode. Answer **No**
(or cancel the number entry), and it asks **"Play Solo Mode instead?"**. Answer Yes and the picker opens:

| key | number picker |
|---|---|
| Up / Down | next / previous number |
| Right / Left | +10 / -10 |
| R / L | +100 / -100 |
| A | choose (a number with several forms opens a form list: Alolan / Galarian / Hisuian forms, Rotom's appliances, Pikachu's caps and so on; B there goes back to the number) |
| B | cancel (no Solo Mode) |

Numbers are the real national numbers (Pikachu is 025, 905 numbers in Unbound) and wrap at both ends. The chosen
Pokémon joins your party at Lv. 5. The starter you pick later goes to the PC, like every other gift.

Solo Mode is offered once, in the new-game questions. It is refused once you have a Pokémon, while Character Mode is
on, or after Solo Mode is chosen. Choosing Solo Mode turns Unbound's species randomizer off (Solo wins, as Character
Mode does).

## Rules in play

- **Only the family battles.** The family is every evolution and pre-evolution and every form (Eevee's family
  includes all its evolutions, and a Mega Evolution counts as its base Pokémon). Each battle is given a party of just
  the family's non-egg members, in party order. Other Pokémon you carry can't be sent out or switched in, and they
  gain no EXP. If the family is defeated, you black out. After the battle every Pokémon is back in its own slot.
- **Every wild catch is guaranteed**, any species, any ball, any HP. A catch joins the party (the PC when it is full).
- **Gifts go straight to the PC** (you can withdraw them). The first Pokémon, into an empty party, still goes to
  the party.
- **Double battles:** a trainer who battles in doubles is fought as a **single battle** against the same team when
  fewer than two family members can fight (CFRU's own rule, applied to the family). A two-trainer battle you start by
  talking to them needs two family members able to fight. Exception: when two trainers spot you at once, the game
  decides on your whole party; if only one family member can fight, that one battle uses your whole party.
- Link and recorded battles, the Safari Zone, the Battle Tower / Sands / Circus and the other facility battle types
  CFRU flags keep the whole party. If no family member in the party can fight, a battle uses the whole party (as
  normal) rather than starting with nothing to send out.
- Battle-only forms (Megas, Gigantamax, Primal and the forms a battle switches) can't be picked.
- Character Mode is off in a Solo save. Everything that applies to every save still does (EXP rate, Extras, HMs from
  the bag, free tutors).

Not done yet: eggs and in-game trades still put their Pokémon in the party (not the PC).

## Code

| piece | where |
|---|---|
| state | var 0x51E2 = the chosen species (0 = off); 0x51E5 / 0x51E9 hold the battle copy's pointer for one battle. No script var operand or literal in the base ROM. NOT 0x51F8 / 0x51F9: the live harness's script-queue slot |
| tables | `tools/character_mode/solo_dex.py` (the DPE donor: species.h, Species_To_Pokdex_Table.c, the evolution table, the ROM's own name table) -> `../cfru-kit/tools/cfru_solo.py`. Labels are stored only for numbers with several forms; the others print the game's species name |
| code | `src/solo_mode.c` at 0x08B47000, tables / texts / the prompt script from 0x08B48000 (the injection block's blank tail below the crit stub, in BL reach of the catch-odds site) |
| prompt | the opt-in's No / cancel branch (8 bytes: clearflag CM; setvar id 0) -> `call <Solo prompt>; nop x3`; the prompt replays those two commands, then yes/no -> `callnative CM_SoloPickerOpen` -> `givemon VAR_SOLO, 5` |
| battle start | CB2_InitBattle's first BL (MoveSaveBlocks_ResetHeap, 0x0800FD9E) -> CheckHeap+32 trampoline -> `CM_SoloResetHeap` (same vanilla site as RR) |
| battle end | CFRU's end-of-battle tails: Unbound has three copies; the pool words 0x08966CD4 (a wild battle ends here, seen live), 0x0882F6A4 and 0x088B6030 -> `CM_SoloFinishBattle` |
| gift / catch | GiveMonToPlayer's entry trampoline word (0x089C9060, was `CharacterMode_GiveMonToPlayer`) -> `CM_SoloGiveGate`: out of battle with a party -> the PC; else Character Mode's gate as before |
| catch odds | the odds compare's BL (0x089C8D58, was `CharacterMode_CatchOddsStub`) -> `CM_SoloCatchOddsStub`: 255 in Solo, else `CharacterMode_CatchOdds` |
| doubles | `gSpecials[0x3D]` -> `CM_SoloHasEnoughMons` (FireRed's double-trainer scripts 0x081A4F00 / 0x081A4F83, CFRU's two-opponent scripts 0x089A5405 / 0x089A544E) |

Controls: `CM_NO_SOLO=1` builds `build/unbound-cm_nosolo.gba`, the previous release byte for byte (`30a7b175`). Solo is
the newest tier: every older control returns before it. `CM_SOLO_OLD_EVO=1` drops the level-up remap.

## Verified

- Static: `tools/tests/check_solo.py`, 12 checks and 12 tampers, plus `--control` on the `CM_NO_SOLO` build and the
  shipping ROM differing from it only in Solo's bytes. `verify_artifacts.py` checks the rest through `solo_off_view`;
  the Legacy / behaviour / move checkers run on the `CM_NO_SOLO` build.
- Live: `tools/test_harness/run_solo_test.sh`, 8 runs from the free-roam checkpoint (headless mGBA; scene scripts in
  test-only ROM copies, since high EWRAM is overwritten during a battle):
  - picker: the real prompt -> Yes -> No. 026 -> form list -> Raichu-Alola given at Lv. 5, VAR_SOLO set; refused with a
    Pokémon already in the party
  - battle: party [Pidgey Lv10, Ivysaur Lv10] with Bulbasaur: the battle's party is Ivysaur alone, Pidgey gains no
    EXP, the party is [Pidgey, Ivysaur] afterwards (control: Pidgey leads and gains EXP)
  - catch: wild Mewtwo Lv50 caught with the first Poké Ball and merged into the party (control: not caught)
  - gift: the second gift is boxed (control: party of 2)
- The new-game intro reaches the prompt organically: `mk_checkpoint_field.lua` sees "Play Solo Mode instead?" after
  answering No to Character Mode (and answers No, so its checkpoint stays a plain save).

Not seen: a whiteout in Solo, a full-party catch going to the PC, a partner battle, a two-trainer battle, a doubles
trainer fought as a single (RR saw it live; same CFRU rule here), an evolution after a Solo battle.
