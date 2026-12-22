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
  fewer than two family members can fight (CFRU's own rule, applied to the family). A **two-trainer battle** (talked
  to, or two trainers who spot you at once) with only one family member able to fight is a **1-vs-2 double**: your
  one Pokémon faces both trainers, and your second battle slot stays empty (since 2026-12-08; before, a talked-to
  pair refused and a spotting pair used your whole party). The duplicate may show for a moment during the send-out
  animation before the empty slot is cleared.
- Link and recorded battles, the Safari Zone, the Battle Tower / Sands / Circus and the other facility battle types
  CFRU flags keep the whole party. If no family member in the party can fight, a battle uses the whole party (as
  normal) rather than starting with nothing to send out.
- Battle-only forms (Megas, Gigantamax, Primal and the forms a battle switches) can't be picked.
- Character Mode is off in a Solo save. Everything that applies to every save still does (EXP rate, Extras, free tutors).
  The "HMs from the bag" rule and the evolution items in Marts are for Character Mode only.

Gifts to the PC (2026-12-08, user ruling): scripted eggs (`giveegg`) and every `givemon` already went through
GiveMonToPlayer's gate. A Daycare egg (GiveEggFromDaycare's own Memcpy into party slot 5) is boxed instead, and an
in-game trade's received Pokémon (the trade scene copies it over the traded-away slot, `VAR 0x8005`) is boxed by the
trade tails' sweep. Both keep the old behaviour when the boxes are full (the egg) or when the box would leave the party
with no family member (the trade).

## Code

| piece | where |
|---|---|
| state | var 0x51E2 = the chosen species (0 = off); 0x51E5 / 0x51E9 hold the battle copy's pointer for one battle. No script var operand or literal in the base ROM. NOT 0x51F8 / 0x51F9: the live harness's script-queue slot |
| tables | `tools/character_mode/solo_dex.py` (the DPE donor: species.h, Species_To_Pokdex_Table.c, the evolution table, the ROM's own name table) -> `../cfru-kit/tools/cfru_solo.py`. Labels are stored only for numbers with several forms; the others print the game's species name |
| code | `src/solo_mode.c` at 0x08B47000, tables / texts / the prompt script from 0x08B48400 (the injection block's blank tail below the crit stub, in BL reach of the catch-odds site) |
| prompt | the opt-in's No / cancel branch (8 bytes: clearflag CM; setvar id 0) -> `call <Solo prompt>; nop x3`; the prompt replays those two commands, then yes/no -> `callnative CM_SoloPickerOpen` -> `givemon VAR_SOLO, 5` |
| battle start | CB2_InitBattle's first BL (MoveSaveBlocks_ResetHeap, 0x0800FD9E) -> CheckHeap+32 trampoline -> `CM_SoloResetHeap` (same vanilla site as RR) |
| battle end | CFRU's end-of-battle tails: Unbound has three copies; the pool words 0x08966CD4 (a wild battle ends here, seen live), 0x0882F6A4 and 0x088B6030 -> `CM_SoloFinishBattle` |
| gift / catch | GiveMonToPlayer's entry trampoline word (0x089C9060, was `CharacterMode_GiveMonToPlayer`) -> `CM_SoloGiveGate`: out of battle with a party -> the PC; else Character Mode's gate as before |
| catch odds | the odds compare's BL (0x089C8D58, was `CharacterMode_CatchOddsStub`) -> `CM_SoloCatchOddsStub`: 255 in Solo, else `CharacterMode_CatchOdds` |
| Daycare egg | GiveEggFromDaycare's Memcpy literal (0x089D42A0, was 0x081E5E79) -> `CM_SoloEggCopy`: Solo on, a party, dst = party slot 5, 100 bytes -> `SendMonToPC`; anything else is the plain Memcpy |
| in-game trade | `gSpecials[0x1AF]` (was `CharacterMode_SweepPartyToPC`, the same special the hatch and PC-exit tails use) -> `CM_SoloSweep`: when the script pointer is inside the trade tails' blob (`SOLO_TRADE_TAIL_*`), boxes party slot `VAR 0x8005` and compacts; otherwise Character Mode's sweep |
| doubles | `gSpecials[0x3D]` -> `CM_SoloHasEnoughMons` (FireRed's double-trainer scripts 0x081A4F00 / 0x081A4F83, CFRU's two-opponent scripts 0x089A5405 / 0x089A544E): one living family member is enough for all four |
| 1-vs-2 | a two-opponent double with one family member: `CM_SoloResetHeap` adds a fainted clone in slot 1 (outside the slot map). FireRed's `SetBattlePartyIds` finds no second living mon and leaves the player's second battler on slot 0 (the same Pokémon twice), so TryDoEventsBeforeFirstTurn's pool word (0x08013860, was CFRU's BattleBeginFirstTurn 0x089BB82D) -> `CM_SoloBeginFirstTurn`: once, after the intro, it moves that battler onto the clone, sets its HP to 0 and its `gAbsentBattlerFlags` bit, and hides its healthbox and sprite (the state the engine reaches itself when a partner faints with nothing left to send), then calls CFRU's routine |

Controls: `CM_NO_SOLO=1` builds `build/unbound-cm_nosolo.gba`, the previous release byte for byte (`d7feb928`, which is release `30a7b175` with the 2026-12-21 relearner fix). Solo is
the newest tier: every older control returns before it. Behaviour cards round 3 (2026-12-11; edits tagged `"round": 3`
in `tools/character_mode/behaviour_cards.json`, code in 0x08B4E800-0x08B4F000, so the Solo window now ends at 0x08B4E800) is
newer than Solo: `CM_NO_BEH3=1` builds `build/unbound-cm_nobeh3.gba` (= the Solo release `7199ba38`), `CM_NO_SOLO` drops
round 3 too, `check_solo.py` allows its bytes, and `check_behaviour.py` pins them as shipping vs `CM_NO_BEH3`. Round 4 (2026-12-11; `"round": 4`: Sticky Hold, Anger Point, Explosion / Self-Destruct, stubs at 0x08B4E874-0x08B4E8AA) is the newest tier: `CM_NO_BEH4=1` builds `build/unbound-cm_nobeh4.gba` (= the round-3 release `17f30da0`), every older control drops it too, and `check_behaviour.py` pins it as shipping vs `CM_NO_BEH4`. `CM_SOLO_OLD_EVO=1` drops the level-up remap. `CM_SOLO_OLD_TWO=1`
puts back the old two-opponent early return (whole party).

## Verified

- Static: `tools/tests/check_solo.py`, 14 checks and 15 tampers (incl. the first-turn pool word, the egg literal, gSpecials[0x1AF]), plus `--control` on the `CM_NO_SOLO` build and the
  shipping ROM differing from it only in Solo's bytes. `verify_artifacts.py` checks the rest through `solo_off_view`;
  the Legacy / behaviour / move checkers run on the `CM_NO_SOLO` build.
- Live: `tools/test_harness/run_solo_test.sh`, 18 runs from the free-roam checkpoint (headless mGBA; scene scripts in
  test-only ROM copies, since high EWRAM is overwritten during a battle):
  - picker: the real prompt -> Yes -> No. 026 -> form list -> Raichu-Alola given at Lv. 5, VAR_SOLO set; refused with a
    Pokémon already in the party
  - battle: party [Pidgey Lv10, Ivysaur Lv10] with Bulbasaur: the battle's party is Ivysaur alone, Pidgey gains no
    EXP, the party is [Pidgey, Ivysaur] afterwards (control: Pidgey leads and gains EXP)
  - catch: wild Mewtwo Lv50 caught with the first Poké Ball and merged into the party (control: not caught)
  - gift: the second gift is boxed (control: party of 2)
  - two-opponent double (2026-12-08; `trainerbattle 0xB`, two trainers), Solo = Bulbasaur with one Ivysaur: the
    player's second battler is absent with 0 HP and one Ivysaur faces both trainers (screenshot: one player healthbox);
    won with [Pidgey, Ivysaur] and with Ivysaur alone, lost with Ivysaur Lv5 (a blackout; Pidgey never sent in); the
    party comes back in its own slots, VAR_SOLO kept (control: Solo off, the whole party). Negative controls: the
    pool word restored (a second full-HP Ivysaur) and `CM_SOLO_OLD_TWO=1` (Pidgey leads) both fail the run.
- The new-game intro reaches the prompt organically: `mk_checkpoint_field.lua` sees "Play Solo Mode instead?" after
  answering No to Character Mode (and answers No, so its checkpoint stays a plain save).

  - gifts (2026-12-08): `egg_on/off` (scripted `giveegg`: boxed / party of 2), `eggcopy_on/off` (the Daycare Memcpy literal,
    called through a test stub with a Pidgey as the \"egg\": slot 5 empty with Solo on, filled with it off), `trade_on/off`
    (the shared trade subroutine at 0x09E9459C: party [Bulbasaur] with Solo on, the received Pokémon replaces Pidgey with it off)

Not seen: a real Daycare with a bred egg (the Memcpy call is tested through a stub, not GiveEggFromDaycare itself), a full-party catch going to the PC, a partner battle, two trainers spotting the player at once (same
battle-type flags as the scene above), a doubles
trainer fought as a single (RR saw it live; same CFRU rule here), an evolution after a Solo battle.
