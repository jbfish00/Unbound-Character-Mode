/* Solo Mode for Pokemon Unbound (CFRU), 2026-12-05. Ported from Radical Red's src/solo_mode.c (2026-11-30).
 *
 * Rulings: ../../game_plans/SOLO_MODE_PLAN.md section 0. Pick one Pokemon by national dex number in the new-game opt-in
 * (answer No to Character Mode, then Yes to Solo Mode), get it at Lv5, and only its family battles. Design = RR's: every
 * battle gets a family-only COPY of the party; afterwards the battle party goes back to its slots by a slot map.
 *
 * Hooks (tools/build_patch.py "Solo Mode"):
 *  - CB2_InitBattle's first BL (MoveSaveBlocks_ResetHeap, 0x0800FD9E) -> CheckHeap+32 trampoline -> CM_SoloResetHeap
 *    (same vanilla code as RR): the family copy BEFORE CFRU builds the battle (its ViableMonCount double decisions).
 *  - CFRU's end-of-battle pool word 0x0882F6A4 (RR 0x09002748) -> CM_SoloFinishBattle.
 *  - GiveMonToPlayer's entry trampoline word (0x089C905C + 4, today CharacterMode_GiveMonToPlayer) -> CM_SoloGiveGate:
 *    Unbound sends gifts AND catches through that one function, so the gate tells them apart by gMain.inBattle.
 *  - The catch-odds BL at 0x089C8D58 (today CharacterMode_CatchOddsStub) -> CM_SoloCatchOddsStub: odds 255 in Solo.
 *  - gSpecials[0x3D] HasEnoughMonsForDoubleBattle -> CM_SoloHasEnoughMons (same table and FireRed scripts as RR; CFRU's
 *    two two-opponent scripts sit at 0x089A5405 / 0x089A544E here).
 *  - The opt-in's No / cancel branch calls the Solo prompt block -> callnative CM_SoloPickerOpen.
 *
 * State: VAR_SOLO = species (0 = off; CM wins when its flag is set). VAR_SOLO_HI/LO = the battle copy's heap pointer
 * for one battle. No mutable statics, no string literals (the build keeps .text only).
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed short s16;
typedef signed int s32;
typedef volatile unsigned short vu16;

#define TEXT __attribute__((section(".text")))

#ifndef VAR_SOLO
#error "compile with -DVAR_SOLO -DVAR_SOLO_HI -DVAR_SOLO_LO and the SOLO_* table addresses"
#endif

#define FLAG_CHARACTER_MODE 0x18F8
#define FLAG_SPECIES_RANDOMIZER 0x9FD   /* Unbound's randomizer: Solo wins, as Character Mode does */
#define NUM_SPECIES         1294
#define MON_SIZE            100
#define MON_DATA_SPECIES    11
#define MON_DATA_IS_EGG     45
#define MON_DATA_HP         57
#define EOS 0xFF

/* --- vanilla FireRed (BPRE.ld; CFRU keeps these) --- */
#define FlagGet      ((u8  (*)(u16))                 0x0806E6D1)
#define VarGet       ((u16 (*)(u16))                 0x0806E569)
#define VarSet       ((u8  (*)(u16, u16))            0x0806E585)
#define GetMonData   ((u32 (*)(void *, int, void *)) 0x0803FBE9)
#define ZeroMonData  ((void (*)(void *))             0x0803D995)
#define CalculatePlayerPartyCount ((u8 (*)(void))    0x08040C3D)
#define MoveSaveBlocks_ResetHeap  ((void (*)(void))  0x0804C0A5)
#define FreeResetData_ReturnToOvOrDoEvolutions ((void (*)(void)) 0x08015A31)
#define HasEnoughMonsForDoubleBattle ((void (*)(void)) 0x080A01F5)
#define ConvertIntToDecimalStringN ((u8 *(*)(u8 *, s32, u8, u8)) 0x08008E79)
#define Malloc       ((void *(*)(u32))               0x08002B9D)
#define Free         ((void (*)(void *))             0x08002BC5)
#define FlagClear    ((u8  (*)(u16))                 0x0806E6A9)
#define SetMonData   ((void (*)(void *, int, const void *)) 0x0804037D)
/* --- Unbound / CFRU (src/unbound.ld) --- */
#define SendMonToPC          ((u8 (*)(void *))       0x08A04CB1)
#define TryFormRevert        ((void (*)(void *))     0x089E5E01)
#define TryRevertMega        ((void (*)(void *))     0x089F77B1)
#define TryRevertGigantamax  ((void (*)(void *))     0x089D9D35)
#define TryRevertOriginFormes ((void (*)(void *, u8)) 0x089E5D09)
#define Memcpy              ((void (*)(void *, const void *, u32)) 0x081E5E79)
#define CompactPartySlots   ((void (*)(void))   0x080937DD)
#define CM_Sweep            ((void (*)(void))       CM_SWEEP_ADDR)   /* CharacterMode_SweepPartyToPC */
#define MON_CANT_GIVE 2
#define CM_GiveMonToPlayer   ((u8 (*)(void *))       CM_GIVE_ADDR)   /* CharacterMode_GiveMonToPlayer (src/character_mode.c) */
#define CM_CatchOdds         ((u32 (*)(u32))         CM_ODDS_ADDR)   /* CharacterMode_CatchOdds */
#define gSaveBlock2Ptr    (*(u8 * volatile *) 0x0300500C)
#define gMainInBattleByte (*(volatile u8 *) (0x030030F0 + 0x439))
#define GMAIN_INBATTLE_BIT 0x2
#define MON_DATA_OT_NAME   7
#define MON_DATA_OT_GENDER 49
#define MON_DATA_OT_ID     1

#define gPlayerParty      ((u8 *) 0x02024284)
#define gPlayerPartyCount (*(volatile u8 *) 0x02024029)
#define gBattleTypeFlags  (*(volatile u32 *) 0x02022B4C)
#define gLeveledUpInBattle (*(volatile u8 *) 0x03004FD4)
#define gBattleMainFunc   (*(void (* volatile *)(void)) 0x03004F84)
#define gSpecialVar_Result (*(volatile u16 *) 0x020370D0)
#define gScriptPtr        (*(const u8 * volatile *) (0x03000EB0 + 8))   /* sGlobalScriptContext.scriptPtr */

/* CFRU battle type flags (include/constants/battle.h) */
#define BATTLE_TYPE_TRAINER        0x00000008
#define BATTLE_TYPE_INGAME_PARTNER 0x00400000
#define BATTLE_TYPE_TWO_OPPONENTS  0x00200000
#define SOLO_SKIP_TYPES (0x00000002 /* LINK */ | 0x00000080 /* SAFARI */ | 0x00000100 /* BATTLE_TOWER */ \
    | 0x00000200 /* OLD_MAN */ | 0x00000800 /* EREADER */ | 0x00010000 /* POKE_DUDE */ | 0x00080000 /* TRAINER_TOWER */ \
    | 0x01000000 /* MOCK */ | 0x02000000 /* BATTLE_SANDS */ | 0x04000000 /* BATTLE_CIRCUS */)

#define SOLO_FAMILY ((const u16 *) SOLO_FAMILY_ADDR)

static void copy(u8 *d, const u8 *s, u32 n)
{
    u32 i;

    for (i = 0; i < n; i += 4)
        *(u32 *) (d + i) = *(const u32 *) (s + i);
}

u16 CM_SoloSpecies(void)
{
    u16 s = VarGet(VAR_SOLO);

    if (s == 0 || s >= NUM_SPECIES || FlagGet(FLAG_CHARACTER_MODE))
        return 0;
    if (FlagGet(FLAG_SPECIES_RANDOMIZER))     /* Solo wins over Unbound's species randomizer, as Character Mode does */
        FlagClear(FLAG_SPECIES_RANDOMIZER);
    return s;
}

static int SoloFighter(u16 solo, u8 *raw, int needAlive)
{
    u32 sp = GetMonData(raw, MON_DATA_SPECIES, 0);

    if (sp == 0 || sp >= NUM_SPECIES || SOLO_FAMILY[sp] != SOLO_FAMILY[solo] || GetMonData(raw, MON_DATA_IS_EGG, 0))
        return 0;
    return !needAlive || GetMonData(raw, MON_DATA_HP, 0) != 0;
}

static int SoloAliveCount(u16 solo)
{
    int i, n = 0;

    for (i = 0; i < 6; i++)
        n += SoloFighter(solo, gPlayerParty + i * MON_SIZE, 1);
    return n;
}

static int PartyHasMon(void)
{
    int i;

    for (i = 0; i < 6; i++)
        if (GetMonData(gPlayerParty + i * MON_SIZE, MON_DATA_SPECIES, 0))
            return 1;
    return 0;
}

/* ------------------------------------------------------------------ gifts and catches */
/* GiveMonToPlayer's entry trampoline -> here. Unbound routes gifts AND catches through that one function.
 * Out of battle with Solo on and a Pokemon already in the party (ruling 9): the gift goes to the PC, prepared the way
 * CharacterMode_GiveMonToPlayer prepares a PC-bound gift (form reverts, the player as OT). Everything else (a catch in
 * battle, the first Pokemon, Solo off) is Character Mode's gate exactly as before; with CM off that is CFRU's own
 * GiveMonToPlayer, so a Solo catch joins the battle party and CM_SoloFinishBattle merges it. */
/* A gift / egg / trade that goes to a box is prepared the way CharacterMode_GiveMonToPlayer prepares a PC-bound gift:
 * form reverts, the player as OT. */
static void SoloPrepForBox(void *mon)
{
    u8 *sb2;

    TryFormRevert(mon);
    TryRevertMega(mon);
    TryRevertGigantamax(mon);
    sb2 = gSaveBlock2Ptr;
    SetMonData(mon, MON_DATA_OT_NAME, sb2 + 0);
    SetMonData(mon, MON_DATA_OT_GENDER, sb2 + 8);
    SetMonData(mon, MON_DATA_OT_ID, sb2 + 10);
    TryRevertOriginFormes(mon, 1);
}

u8 CM_SoloGiveGate(void *mon)
{
    if (!CM_SoloSpecies() || (gMainInBattleByte & GMAIN_INBATTLE_BIT) || !PartyHasMon())
        return CM_GiveMonToPlayer(mon);
    SoloPrepForBox(mon);
    return SendMonToPC(mon);
}

/* Daycare egg (2026-12-08, user ruling: eggs go to the PC in Solo). GiveEggFromDaycare ends with
 * Memcpy(&gPlayerParty[5], &egg, 100); CompactPartySlots(); CalculatePlayerPartyCount() (both ROMs' Memcpy literal ->
 * here). With Solo on and a party, the egg is boxed instead and slot 5 is left alone (the compaction is then a no-op).
 * Full boxes: fall through to the party copy, as before. Every other Memcpy of that function passes through unchanged. */
void CM_SoloEggCopy(void *dst, const void *src, u32 n)
{
    if ((u8 *) dst == gPlayerParty + 5 * MON_SIZE && n == MON_SIZE && CM_SoloSpecies() && PartyHasMon()) {
        SoloPrepForBox((void *) src);
        if (SendMonToPC((void *) src) != MON_CANT_GIVE)
            return;
    }
    Memcpy(dst, src, n);
}

/* In-game trade (2026-12-08, same ruling): the three trade junctions' tail script runs `special 0x1AF`
 * (CharacterMode_SweepPartyToPC; the egg-hatch and PC-exit tails use the same special). gSpecials[0x1AF] -> here. The
 * trade tails are told apart by where the script pointer is (their blob, SOLO_TRADE_TAIL_*). The trade scene put the
 * received Pokemon into the traded-away slot (VAR 0x8005): box it, unless that would leave the party with no family
 * member or empty. Everything else = Character Mode's sweep (a no-op with CM off). */
void CM_SoloSweep(void)
{
    u32 sp = (u32) gScriptPtr;

    if (sp >= SOLO_TRADE_TAIL_ADDR && sp < SOLO_TRADE_TAIL_ADDR + SOLO_TRADE_TAIL_LEN && CM_SoloSpecies()) {
        u16 solo = CM_SoloSpecies(), slot = VarGet(0x8005);
        u8 *mon = gPlayerParty + (slot % 6) * MON_SIZE;
        int i, others = 0;

        if (slot < 6 && gPlayerPartyCount > 1) {
            for (i = 0; i < 6; i++)
                if (i != slot && SoloFighter(solo, gPlayerParty + i * MON_SIZE, 0))
                    others++;
            if (others || !SoloFighter(solo, mon, 0)) {
                SoloPrepForBox(mon);
                if (SendMonToPC(mon) != MON_CANT_GIVE) {
                    ZeroMonData(mon);
                    CompactPartySlots();
                    CalculatePlayerPartyCount();
                }
            }
        }
        return;
    }
    CM_Sweep();
}

/* The catch decision at 0x089C8D58 (cmp r5,#254; bls) was a BL to CharacterMode_CatchOddsStub; it is now a BL here.
 * Same contract: odds in r5, back to 0x089C8D5D (caught) when above 254, else to 0x089C8E25. Solo: every catch sure. */
u32 CM_SoloCatchOdds(u32 odds)
{
    if (CM_SoloSpecies())
        return 255;
    return CM_CatchOdds(odds);
}

__attribute__((naked)) void CM_SoloCatchOddsStub(void)
{
    __asm__ volatile(
        "push {lr}\n\t"
        "mov r0, r5\n\t"
        "bl CM_SoloCatchOdds\n\t"
        "mov r5, r0\n\t"
        "pop {r1}\n\t"          /* 0x089C8D5D: the caught path, Thumb bit set */
        "cmp r5, #254\n\t"
        "bhi 1f\n\t"
        "add r1, #200\n\t"      /* 0x089C8E25: the original bls target */
        "1:\n\t"
        "bx r1\n\t");
}

/* ------------------------------------------------------------------ battles */
struct SoloCopy { u8 party[600]; u8 map[6]; u8 n; u8 pad; };   /* pad: SOLO_PAD_* bits (the 1-vs-2 clone) */
#define SOLO_PAD_FIXUP 1   /* CM_SoloBeginFirstTurn still has to make the second battler absent */
#define SOLO_PAD_CLONE 2   /* battle slot 1 is the fainted clone: never merged back, never taken for a catch */

static struct SoloCopy *CopyGet(void)
{
    return (struct SoloCopy *) (((u32) VarGet(VAR_SOLO_HI) << 16) | VarGet(VAR_SOLO_LO));
}

static void CopySet(void *p)
{
    VarSet(VAR_SOLO_HI, (u16) ((u32) p >> 16));
    VarSet(VAR_SOLO_LO, (u16) ((u32) p & 0xFFFF));
}

void CM_SoloResetHeap(void)
{
    struct SoloCopy *b;
    u16 solo;
    int i, k, lim, lone;

    MoveSaveBlocks_ResetHeap();
    CopySet(0);                               /* never a stale pointer */
    solo = CM_SoloSpecies();
    if (!solo || (gBattleTypeFlags & SOLO_SKIP_TYPES) || SoloAliveCount(solo) == 0)
        return;
    /* Two trainers at once (talked to, or two who spotted the player together): CFRU decided that double
     * (BATTLE_TYPE_TWO_OPPONENTS | DOUBLE, set before this point). With one living family member it stays a double
     * with ONE player Pokemon (user 2026-12-07: a 1-vs-2 double is fine): FireRed's battle start would send the same
     * mon twice, so the copy gets a fainted clone in slot 1 and CM_SoloBeginFirstTurn makes the second battler absent.
     * (Until 2026-12-08 this battle kept the whole party; CM_SOLO_OLD_TWO=1 builds that.) Every other double is decided
     * by CFRU after this copy (ViableMonCount on the family): a doubles trainer or a wild double becomes a single. */
    lone = (gBattleTypeFlags & BATTLE_TYPE_TWO_OPPONENTS) && !(gBattleTypeFlags & BATTLE_TYPE_INGAME_PARTNER)
        && SoloAliveCount(solo) < 2;
#ifdef CM_SOLO_OLD_TWO
    if (lone)
        return;                               /* control: the shipped early return (whole party fights) */
#endif
    b = Malloc(sizeof(struct SoloCopy));
    if (b == 0)
        return;
    copy(b->party, gPlayerParty, 600);
    lim = (gBattleTypeFlags & BATTLE_TYPE_INGAME_PARTNER) ? 3 : 6;
    for (i = 0, k = 0; i < 6; i++)
        if (k < lim && SoloFighter(solo, b->party + i * MON_SIZE, lone)) {
            copy(gPlayerParty + k * MON_SIZE, b->party + i * MON_SIZE, MON_SIZE);
            b->map[k++] = (u8) i;
        }
    b->n = (u8) k;
    b->pad = 0;
    /* A two-opponent double with one living family member (user 2026-12-07: a 1-vs-2 double is fine). Slot 1 gets a
     * fainted (HP 0) clone. FireRed's SetBattlePartyIds still sends slot 0 for the player's second battler (it finds no
     * other living mon and leaves the index at 0), so CM_SoloBeginFirstTurn (SOLO_PAD_FIXUP) moves battler 2 onto the
     * clone, marks it absent and hides it after the intro: the engine's own "partner fainted, nothing to send" state.
     * The clone is outside map[] / n, so CM_SoloFinishBattle never merges it back (the real party is restored from
     * b->party). */
    if (lone && k == 1) {
        b->pad = SOLO_PAD_FIXUP | SOLO_PAD_CLONE;
        u16 zero = 0;
        copy(gPlayerParty + MON_SIZE, gPlayerParty, MON_SIZE);
        SetMonData(gPlayerParty + MON_SIZE, MON_DATA_HP, &zero);
        k = 2;
    }
    for (i = k; i < 6; i++)
        ZeroMonData(gPlayerParty + i * MON_SIZE);
    CalculatePlayerPartyCount();
    CopySet(b);
}

void CM_SoloFinishBattle(void)
{
    struct SoloCopy *b = CopyGet();
    int k, j;
    u8 lv, nlv = 0;

    gBattleMainFunc = FreeResetData_ReturnToOvOrDoEvolutions;
    if (b) {
        lv = gLeveledUpInBattle;
        for (k = 0; k < b->n; k++) {
            copy(b->party + b->map[k] * MON_SIZE, gPlayerParty + k * MON_SIZE, MON_SIZE);
#ifndef CM_SOLO_OLD_EVO
            if (lv & (1 << k))
                nlv |= (u8) (1 << b->map[k]);
#else
            nlv = lv;                         /* negative control: battle-slot bits on the real party */
#endif
        }
        if (!(gBattleTypeFlags & BATTLE_TYPE_TRAINER))
            /* a wild catch joined the battle party. Skip the clone: the TRAINER bit is not a safe guard for it (RR's
             * two-opponent battle has lost it by here, and the clone leaked into the party, 2026-12-08) */
            for (k = b->n + ((b->pad & SOLO_PAD_CLONE) ? 1 : 0); k < 6; k++) {
                u8 *src = gPlayerParty + k * MON_SIZE;
                if (!GetMonData(src, MON_DATA_SPECIES, 0))
                    continue;
                for (j = 0; j < 6 && GetMonData(b->party + j * MON_SIZE, MON_DATA_SPECIES, 0); j++)
                    ;
                if (j < 6)
                    copy(b->party + j * MON_SIZE, src, MON_SIZE);
                else
                    SendMonToPC(src);
            }
        copy(gPlayerParty, b->party, 600);
        CalculatePlayerPartyCount();
        gLeveledUpInBattle = nlv;
        Free(b);
        CopySet(0);
    }
    FreeResetData_ReturnToOvOrDoEvolutions();
}

/* CFRU's first-turn hook: TryDoEventsBeforeFirstTurn (0x0801385C) is `ldr r0,=BattleBeginFirstTurn; bx r0`, pool word
 * 0x08013860 = 0x089BB82D. That word -> here. It is gBattleMainFunc from the end of the intro until the first turn, so it
 * runs every frame then; the 1-vs-2 fix-up runs once, on the first frame the controllers are idle (the intro's send-out
 * is done), then CFRU's routine runs as before. The state written is the one the engine reaches by itself when the
 * player's second battler faints with nothing left to send (atk50 openpartyscreen: absent bit + hidden healthbox). */
#define gBattleExecBuffer      (*(volatile u32 *) 0x02023BC8)   /* gBattleControllerExecFlags */
#define gBattlerPartyIndexes   ((volatile u16 *) 0x02023BCE)
#define gBattlerPositions      ((volatile u8 *) 0x02023BD6)
#define gAbsentBattlerFlags    (*(volatile u8 *) 0x02023D70)
#define gBattleMonHp(i)        (*(volatile u16 *) (0x02023BE4 + (i) * 0x58 + 0x28))   /* gBattleMons[i].hp */
#define gBattlerSpriteIds      ((volatile u8 *) 0x02023D44)
#define gHealthboxSpriteIds    ((volatile u8 *) 0x03004FF0)
#define gSpriteFlagsByte(id)   (*(volatile u8 *) (0x0202063C + (id) * 0x44 + 0x3E))  /* bit 2 = invisible */
#define SetHealthboxSpriteInvisible ((void (*)(u8)) 0x08048189)
#define CFRU_BattleBeginFirstTurn   ((void (*)(void)) 0x089BB82D)
#define B_POSITION_PLAYER_RIGHT 2

void CM_SoloBeginFirstTurn(void)
{
    struct SoloCopy *b = CopyGet();
    int i;

    if (b && (b->pad & SOLO_PAD_FIXUP) && gBattleExecBuffer == 0) {
        b->pad &= ~SOLO_PAD_FIXUP;
        for (i = 0; i < 4; i++)
            if (gBattlerPositions[i] == B_POSITION_PLAYER_RIGHT) {
                gBattlerPartyIndexes[i] = 1;          /* the fainted clone: any write-back for this battler lands there */
                gBattleMonHp(i) = 0;
                gAbsentBattlerFlags |= (u8) (1 << i);
                SetHealthboxSpriteInvisible(gHealthboxSpriteIds[i]);
                gSpriteFlagsByte(gBattlerSpriteIds[i]) |= 4;
            }
    }
    CFRU_BattleBeginFirstTurn();
}

/* gSpecials[0x3D]. From the two FireRed double-trainer scripts (SOLO_DOUBLE_A/B = the script pointer just past
 * `special 0x3D`): one living family member is enough (CFRU then fights it as a single). From CFRU's two two-opponent
 * scripts (SOLO_TWO_A/B): one living family member is enough too; it fights both trainers alone (1-vs-2, see
 * CM_SoloBeginFirstTurn). Until 2026-12-08 these refused ("not enough"). Every other caller (the cable club) keeps the
 * vanilla answer. */
void CM_SoloHasEnoughMons(void)
{
    u16 solo = CM_SoloSpecies();
    u32 at = (u32) gScriptPtr;
    int n;

    HasEnoughMonsForDoubleBattle();
    if (!solo)
        return;
    n = SoloAliveCount(solo);
    if (n == 0)
        return;
    if (at == SOLO_DOUBLE_A || at == SOLO_DOUBLE_B || at == SOLO_TWO_A || at == SOLO_TWO_B)
        gSpecialVar_Result = 0;                       /* PLAYER_HAS_TWO_USABLE_MONS: never refuse (ruling 8: no block) */
}

/* ------------------------------------------------------------------ the picker
 * callnative from the console's "Solo" handler; result in VAR_RESULT: 1 = picked (VAR_SOLO set; the script gives the
 * Pokemon), 2 = refused (Character Mode on, Solo already chosen, or the party is not empty), 0 = cancelled.
 * Up/Down next/previous number, Right/Left +-10, R/L +-100 (snapped, wrapping), A choose (form list when the number
 * has several entries; B there back to the number), B cancel. UI calls are roster_display.c's. */
#define AddWindow            ((u8 (*)(const void *)) 0x08003CE5)
#define RemoveWindow         ((void (*)(u8)) 0x08003E3D)
#define DrawStdWindowFrame   ((void (*)(u8, u8)) 0x080F6F1D)
#define ClearStdWindowAndFrame ((void (*)(u8, u8)) 0x080F6F9D)
#define FillWindowPixelBuffer ((void (*)(u8, u8)) 0x0800445D)
#define CopyWindowToVram     ((void (*)(u8, u8)) 0x08003F21)
#define AddTextPrinterParameterized ((u16 (*)(u8, u8, const u8 *, u8, u8, u8, void *)) 0x08002C49)
#define LoadStdWindowFrameGfx ((void (*)(void)) 0x080F6E9D)
#define ListMenuInit         ((u8 (*)(const void *, u16, u16)) 0x08106FF9)
#define ListMenu_ProcessInput ((s32 (*)(u8)) 0x08107079)
#define DestroyListMenuTask  ((void (*)(u8, u16 *, u16 *)) 0x0810713D)
#define CreateTask           ((u8 (*)(void (*)(u8), u8)) 0x0807741D)
#define DestroyTask          ((void (*)(u8)) 0x08077509)
#define FindTaskIdByFunc     ((u8 (*)(void (*)(u8))) 0x08077689)
#define PlaySE               ((void (*)(u16)) 0x080722CD)
#define EnableBothScriptContexts ((void (*)(void)) 0x08069B35)
#define CreateMonIcon        ((u8 (*)(u16, void *, s16, s16, u8, u32, u32)) 0x08096E19)
#define DestroyMonIcon       ((void (*)(void *)) 0x08097071)
#define LoadMonIconPalette   ((void (*)(u16)) 0x080970E1)
#define FreeMonIconPalette   ((void (*)(u16)) 0x08097169)
#define UpdateMonIconFrame   ((void *) 0x08097229)

#define gTasks   ((struct Task *) 0x03005090)
#define gNewKeys (*(vu16 *) (0x030030F0 + 0x2E))
#define gRepKeys (*(vu16 *) (0x030030F0 + 0x30))
#define gSprites ((u8 *) 0x0202063C)
#define SPRITE_STRIDE 0x44
#define MAX_SPRITES 64
#define TASK_NONE 0xFF
#define SE_SELECT 5
#define FONT_NORMAL 2
#define LIST_CANCEL (-2)
#define KEY_A 0x001
#define KEY_B 0x002
#define KEY_RIGHT 0x010
#define KEY_LEFT 0x020
#define KEY_UP 0x040
#define KEY_DOWN 0x080
#define KEY_R 0x100
#define KEY_L 0x200

#define SOLO_NUMS    ((const u16 *) SOLO_NUMS_ADDR)
#define SOLO_FIRST   ((const u16 *) SOLO_FIRST_ADDR)
#define SOLO_SPECIES ((const u16 *) SOLO_SPECIES_ADDR)
#define SOLO_LABIDX  ((const u16 *) SOLO_LABIDX_ADDR)
#define gSpeciesNames ((const u8 *) 0x0966A98C)   /* live (DPE-repointed) table, stride 11 */
/* Unbound keeps 18-byte labels only for entries of a number with several forms (ROM space); the others print the
 * game's own species name. */
static const u8 *SOLO_LABEL(u16 e)
{
    u16 k = SOLO_LABIDX[e];

    if (k == 0xFFFF)
        return gSpeciesNames + (u32) SOLO_SPECIES[e] * 11;
    return (const u8 *) SOLO_LABELS_ADDR + (u32) k * 18;
}
#define X_BASE 2000

struct Task { void (*func)(u8); u8 isActive, prev, next, priority; s16 data[16]; };
struct WindowTemplate { u8 bg, tilemapLeft, tilemapTop, width, height, paletteNum; u16 baseBlock; };
struct ListMenuItem { const u8 *name; s32 id; };
struct ListMenuTemplate {
    const struct ListMenuItem *items;
    void (*moveCursorFunc)(s32, u8, void *);
    void (*itemPrintFunc)(u8, s32, u8);
    u16 totalItems;
    u16 maxShowed;
    u8 windowId, header_X, item_X, cursor_X;
    u8 upText_Y:4, cursorPal:4;
    u8 fillValue:4, cursorShadowPal:4;
    u8 lettersSpacing:3, itemVerticalPadding:3, scrollMultiple:2;
    u8 fontId:6, cursorKind:2;
};

#define MENU_WIDTH    17
#define MENU_ROWS      6
#define HEADER_WIDTH  22
#define HEADER_HEIGHT  2
#define MENU_TOP      (1 + HEADER_HEIGHT + 2)
#define ICON_WIN_LEFT 20
#define ICON_WIN_TOP   8
#define ICON_WIN_SIZE  5
#define ICON_X 180
#define ICON_Y  80

#define tListTaskId  data[0]
#define tWindowId    data[1]
#define tHeaderId    data[2]
#define tIconSprite  data[3]
#define tPtrHi       data[4]
#define tPtrLo       data[5]
#define tIconWinId   data[6]
#define tIconSpecies data[7]
#define tIdx         data[8]
#define tMode        data[9]          /* 0 number entry, 1 form list */

static const struct WindowTemplate sMenuWindow TEXT = { 0, 1, MENU_TOP, MENU_WIDTH, 2 * MENU_ROWS, 15, 1 };
static const struct WindowTemplate sHeaderWindow TEXT = { 0, 1, 1, HEADER_WIDTH, HEADER_HEIGHT, 15,
                                                          1 + MENU_WIDTH * 2 * MENU_ROWS };
static const struct WindowTemplate sIconWindow TEXT = { 0, ICON_WIN_LEFT, ICON_WIN_TOP, ICON_WIN_SIZE, ICON_WIN_SIZE, 15,
                                                        1 + MENU_WIDTH * 2 * MENU_ROWS + HEADER_WIDTH * HEADER_HEIGHT };

static void Solo_HandleInput(u8 taskId);

static void *TaskPtr(u8 taskId)
{
    return (void *) (((u32) (u16) gTasks[taskId].tPtrHi << 16) | (u16) gTasks[taskId].tPtrLo);
}

static void SetTaskPtr(u8 taskId, void *p)
{
    gTasks[taskId].tPtrHi = (s16) ((u32) p >> 16);
    gTasks[taskId].tPtrLo = (s16) ((u32) p & 0xFFFF);
}

static void DestroyIcon(u8 taskId)
{
    if (gTasks[taskId].tIconSprite != MAX_SPRITES) {
        DestroyMonIcon(gSprites + gTasks[taskId].tIconSprite * SPRITE_STRIDE);
        FreeMonIconPalette((u16) gTasks[taskId].tIconSpecies);
        gTasks[taskId].tIconSprite = MAX_SPRITES;
    }
}

static void ShowIcon(u8 taskId, u16 species)
{
    u8 id;

    DestroyIcon(taskId);
    LoadMonIconPalette(species);
    id = CreateMonIcon(species, UpdateMonIconFrame, ICON_X, ICON_Y, 0, 0, 0);
    if (id >= MAX_SPRITES) {
        FreeMonIconPalette(species);
        return;
    }
    gSprites[id * SPRITE_STRIDE + 5] &= ~0x0C;
    gTasks[taskId].tIconSprite = id;
    gTasks[taskId].tIconSpecies = species;
}

static void Redraw(u8 taskId)
{
    u8 *buf = TaskPtr(taskId), *p = buf;
    const u8 *s;
    u16 idx = (u16) gTasks[taskId].tIdx, no = SOLO_NUMS[idx];
    u8 w = gTasks[taskId].tWindowId;

    for (s = (const u8 *) TEXT_SOLO_NO_ADDR; *s != EOS; )
        *p++ = *s++;
    if (no > X_BASE) {
        *p++ = TEXT_X_CHAR;
        no -= X_BASE;
    }
    p = ConvertIntToDecimalStringN(p, no, 2, no > 999 ? 4 : 3);   /* STR_CONV_MODE_LEADING_ZEROS */
    *p = EOS;
    FillWindowPixelBuffer(w, 0x11);
    AddTextPrinterParameterized(w, FONT_NORMAL, buf, 8, 1, 0, 0);
    AddTextPrinterParameterized(w, FONT_NORMAL, SOLO_LABEL(SOLO_FIRST[idx]), 8, 17, 0, 0);
    if (SOLO_FIRST[idx + 1] - SOLO_FIRST[idx] > 1)
        AddTextPrinterParameterized(w, FONT_NORMAL, (const u8 *) TEXT_SOLO_FORMS_ADDR, 8, 33, 0, 0);
    AddTextPrinterParameterized(w, FONT_NORMAL, (const u8 *) TEXT_SOLO_HELP_ADDR, 0, 57, 0, 0);
    CopyWindowToVram(w, 3);
    ShowIcon(taskId, SOLO_SPECIES[SOLO_FIRST[idx]]);
}

void CM_SoloPickerOpen(void)
{
    u8 headerId, windowId, iconWinId, taskId;
    u8 *buf;

    CalculatePlayerPartyCount();
    if (FlagGet(FLAG_CHARACTER_MODE) || VarGet(VAR_SOLO) != 0 || gPlayerPartyCount != 0 || PartyHasMon()) {
        gSpecialVar_Result = 2;
        EnableBothScriptContexts();
        return;
    }
    buf = Malloc(32);
    if (buf == 0) {
        gSpecialVar_Result = 0;
        EnableBothScriptContexts();
        return;
    }
    LoadStdWindowFrameGfx();
    headerId = AddWindow(&sHeaderWindow);
    DrawStdWindowFrame(headerId, 0);
    FillWindowPixelBuffer(headerId, 0x11);
    AddTextPrinterParameterized(headerId, FONT_NORMAL, (const u8 *) TEXT_SOLO_HEAD_ADDR, 0, 1, 0, 0);
    CopyWindowToVram(headerId, 3);
    windowId = AddWindow(&sMenuWindow);
    DrawStdWindowFrame(windowId, 0);
    iconWinId = AddWindow(&sIconWindow);
    DrawStdWindowFrame(iconWinId, 0);
    FillWindowPixelBuffer(iconWinId, 0x11);
    CopyWindowToVram(iconWinId, 3);
    taskId = CreateTask(Solo_HandleInput, 3);
    gTasks[taskId].tListTaskId = TASK_NONE;
    gTasks[taskId].tWindowId = windowId;
    gTasks[taskId].tHeaderId = headerId;
    gTasks[taskId].tIconSprite = MAX_SPRITES;
    gTasks[taskId].tIconWinId = iconWinId;
    gTasks[taskId].tIdx = 0;
    gTasks[taskId].tMode = 0;
    SetTaskPtr(taskId, buf);
    Redraw(taskId);
}

static void Close(u8 taskId, u16 chosen)
{
    if (gTasks[taskId].tListTaskId != TASK_NONE)
        DestroyListMenuTask(gTasks[taskId].tListTaskId, 0, 0);
    Free(TaskPtr(taskId));
    DestroyIcon(taskId);
    ClearStdWindowAndFrame(gTasks[taskId].tWindowId, 1);
    RemoveWindow(gTasks[taskId].tWindowId);
    ClearStdWindowAndFrame(gTasks[taskId].tHeaderId, 1);
    RemoveWindow(gTasks[taskId].tHeaderId);
    ClearStdWindowAndFrame(gTasks[taskId].tIconWinId, 1);
    RemoveWindow(gTasks[taskId].tIconWinId);
    DestroyTask(taskId);
    if (chosen) {
        VarSet(VAR_SOLO, chosen);
        gSpecialVar_Result = 1;
    } else {
        gSpecialVar_Result = 0;
    }
    EnableBothScriptContexts();
}

static void FormCursor(s32 itemId, u8 onInit, void *list)
{
    u8 taskId = FindTaskIdByFunc(Solo_HandleInput);
    (void) list;

    if (taskId == TASK_NONE || itemId <= 0)
        return;
    if (!onInit)
        PlaySE(SE_SELECT);
    ShowIcon(taskId, (u16) itemId);
}

static void OpenForms(u8 taskId)
{
    u16 idx = (u16) gTasks[taskId].tIdx, e0 = SOLO_FIRST[idx], n = SOLO_FIRST[idx + 1] - e0, k;
    struct ListMenuItem *items = Malloc(n * sizeof(struct ListMenuItem));
    struct ListMenuTemplate t;

    if (items == 0)
        return;
    Free(TaskPtr(taskId));
    for (k = 0; k < n; k++) {
        items[k].name = SOLO_LABEL(e0 + k);
        items[k].id = SOLO_SPECIES[e0 + k];
    }
    SetTaskPtr(taskId, items);
    FillWindowPixelBuffer(gTasks[taskId].tWindowId, 0x11);
    t.items = items;
    t.moveCursorFunc = FormCursor;
    t.itemPrintFunc = 0;
    t.totalItems = n;
    t.maxShowed = n < MENU_ROWS ? n : MENU_ROWS;
    t.windowId = gTasks[taskId].tWindowId;
    t.header_X = 0;
    t.item_X = 8;
    t.cursor_X = 0;
    t.upText_Y = 1;
    t.cursorPal = 2;
    t.fillValue = 1;
    t.cursorShadowPal = 3;
    t.lettersSpacing = 1;
    t.itemVerticalPadding = 0;
    t.scrollMultiple = 0;
    t.fontId = FONT_NORMAL;
    t.cursorKind = 0;
    gTasks[taskId].tMode = 1;
    gTasks[taskId].tListTaskId = ListMenuInit(&t, 0, 0);
    CopyWindowToVram(gTasks[taskId].tWindowId, 3);
}

static void CloseForms(u8 taskId)
{
    u8 *buf;

    DestroyListMenuTask(gTasks[taskId].tListTaskId, 0, 0);
    gTasks[taskId].tListTaskId = TASK_NONE;
    Free(TaskPtr(taskId));
    buf = Malloc(32);
    SetTaskPtr(taskId, buf);
    gTasks[taskId].tMode = 0;
    Redraw(taskId);
}

static u16 Snap(s32 value, s32 dir)
{
    s32 i;

    if (dir > 0) {
        for (i = 0; i < SOLO_COUNT; i++)
            if (SOLO_NUMS[i] >= value)
                return (u16) i;
        return 0;
    }
    for (i = SOLO_COUNT - 1; i >= 0; i--)
        if (SOLO_NUMS[i] <= value)
            return (u16) i;
    return SOLO_COUNT - 1;
}

static void Solo_HandleInput(u8 taskId)
{
    u16 keys, idx;
    s32 r, step = 0;

    if (gTasks[taskId].tMode) {
        r = ListMenu_ProcessInput(gTasks[taskId].tListTaskId);
        if (r > 0) {
            PlaySE(SE_SELECT);
            Close(taskId, (u16) r);
        } else if (r == LIST_CANCEL) {
            PlaySE(SE_SELECT);
            CloseForms(taskId);
        }
        return;
    }
    idx = (u16) gTasks[taskId].tIdx;
    if (gNewKeys & KEY_A) {
        PlaySE(SE_SELECT);
        if (SOLO_FIRST[idx + 1] - SOLO_FIRST[idx] > 1)
            OpenForms(taskId);
        else
            Close(taskId, SOLO_SPECIES[SOLO_FIRST[idx]]);
        return;
    }
    if (gNewKeys & KEY_B) {
        PlaySE(SE_SELECT);
        Close(taskId, 0);
        return;
    }
    keys = gRepKeys;
    if (keys & KEY_UP)
        idx = idx + 1 < SOLO_COUNT ? idx + 1 : 0;
    else if (keys & KEY_DOWN)
        idx = idx ? idx - 1 : SOLO_COUNT - 1;
    else if (keys & KEY_RIGHT)
        step = 10;
    else if (keys & KEY_LEFT)
        step = -10;
    else if (keys & KEY_R)
        step = 100;
    else if (keys & KEY_L)
        step = -100;
    else
        return;
    if (step)
        idx = Snap((s32) SOLO_NUMS[idx] + step, step > 0 ? 1 : -1);
    PlaySE(SE_SELECT);
    gTasks[taskId].tIdx = idx;
    Redraw(taskId);
}
