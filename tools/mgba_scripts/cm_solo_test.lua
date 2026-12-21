-- Live layer: Solo Mode (2026-12-05; src/solo_mode.c, ported from Radical Red's cm_solo_test.lua).
-- From the free-roam checkpoint (mk_checkpoint_field.lua: CM answered No, Solo answered No, empty or starter party)
-- the party is cleared, then a scene script written to EWRAM scratch is queued through the build's own debug hook
-- CharacterMode_QueueScriptCb1 (as cm_sure_catch_test.lua). CFRU party data is unencrypted: species +0x20, EXP +0x24,
-- level +0x54.
-- MODE pick     `call <Solo prompt>` (the opt-in's No branch target): A through "Play Solo Mode instead?" (Yes), then
--               KEYS in the picker; party must be the chosen species (EXPECT_SPECIES) at Lv5 and VAR_SOLO set.
--               PREFILL=1: a Pidgey in the party first -> the picker refuses (VAR_RESULT 2), nothing given.
-- MODE battle   givemon Pidgey Lv10, Ivysaur Lv10; [setvar VAR_SOLO Bulbasaur]; wild Zigzagoon Lv2; the battle's party
--               is read mid-battle, then the lead attacks until the battle ends.
-- MODE catch    givemon Pikachu Lv50; [setvar VAR_SOLO Pikachu]; 10 Poke Balls; wild Mewtwo Lv50 (catch rate 3); one
--               ball through the bag.
-- MODE gift     givemon Bulbasaur Lv5; [setvar VAR_SOLO Bulbasaur]; givemon Pidgey Lv5: boxed with Solo on.
-- SOLO_ON=0 runs the same scene with VAR_SOLO left 0 (the control).
-- Env: QUEUE_CB1, PROMPT (Solo prompt script address), PICKER_OPEN (CM_SoloPickerOpen|1), VAR_SOLO_ADDR (EWRAM of the
--      var), MODE, SOLO_ON, KEYS, EXPECT_SPECIES, PREFILL, CM_EXPECT_CHECKS, SHOTS.
local H = dofile("tools/mgba_scripts/harness.lua")
local K = H.KEY
local MODE = os.getenv("MODE")
local ON = os.getenv("SOLO_ON") == "1"
local SHOTS = os.getenv("SHOTS")
local QUEUE = tonumber(os.getenv("QUEUE_CB1"))
local VSOLO = tonumber(os.getenv("VAR_SOLO_ADDR"))
local VAR_SOLO = tonumber(os.getenv("VAR_SOLO"))
local P, MON = H.gPlayerParty, 100
local IN_BATTLE, RESULT, BTF = 0x03003529, 0x020370D0, 0x02022B4C
local SCRATCH, SLOT, CB1 = 0x0203FD00, 0x0203B764, 0x030030F0
local keys, seq = {}, {}
for k in string.gmatch(os.getenv("KEYS") or "", "[^,]+") do seq[#seq + 1] = K[k] end
local bf, mid, ended, exp0, outcome = nil, nil, nil, {}, nil
local cb2, bagAt, pickAt = nil, nil, nil

local function u16(v) return string.char(v & 0xFF, (v >> 8) & 0xFF) end
local function u32(v) return u16(v & 0xFFFF) .. u16((v >> 16) & 0xFFFF) end
local function give(sp, lv) return string.char(0x79) .. u16(sp) .. string.char(lv) .. u16(0) .. string.rep("\0", 9) end
local function setvar(v, x) return string.char(0x16) .. u16(v) .. u16(x) end
local function wild(sp, lv) return string.char(0xB6) .. u16(sp) .. string.char(lv) .. u16(0) .. string.char(0xB7, 0x27) end
local on = ON and setvar(VAR_SOLO, 0) or ""
local s
if MODE == "pick" then
    s = string.char(0x04) .. u32(tonumber(os.getenv("PROMPT"))) .. string.char(0x02)
elseif MODE == "battle" then
    on = ON and setvar(VAR_SOLO, 1) or ""
    s = give(16, 10) .. give(2, 10) .. on .. wild(0x120, 2) .. string.char(0x02)
elseif MODE == "two" or MODE == "dbl" then
    -- a forced two-opponent double (flag 0x909 + VAR_SECOND_OPPONENT 0x5010, then `trainerbattle 3`): CFRU makes it a
    -- double with two trainers. [Pidgey Lv10, Ivysaur Lv100], Solo = Bulbasaur: the family is one Pokemon.
    on = ON and setvar(VAR_SOLO, 1) or ""
    local T = u32(0x087D6C37)
    local cmd = MODE == "dbl" and (string.char(0x5C, 0x04) .. u16(0x177) .. u16(0) .. T .. T .. T) or
        -- CFRU sTwoOpponentBattleParams: mode, A, B (u16), npc A, npc B (u8), local id (u16), intro A/B, defeat A/B,
        -- cannot-battle A/B (u32); the end script is what follows. (2026-12-08: an extra u16 here shifted every
        -- pointer by 2 and the battle "returned" into junk.)
        (string.char(0x5C, 0x0B) .. u16(0x177) .. u16(0x176) .. string.char(0, 0) .. u16(0) ..
        T .. T .. T .. T .. T .. T)
    -- LOSE=1: Ivysaur Lv5, so the lone family member faints and the battle is lost (no Pidgey may be sent in)
    s = (os.getenv("ALONE") and "" or give(16, 10)) .. give(2, os.getenv("LOSE") and 5 or 100) .. on .. cmd .. string.char(0x02)
elseif MODE == "white" then
    -- [Bulbasaur Lv5 (family), Pidgey Lv10]; Solo = Bulbasaur; wild Mewtwo Lv50 KOs Bulbasaur: the family-only battle
    -- party is lost although Pidgey lives, and the whiteout heals the party (2026-12-20)
    on = ON and setvar(VAR_SOLO, 1) or ""
    s = give(1, 5) .. give(16, 10) .. on .. wild(150, 50) .. string.char(0x02)
elseif MODE == "evo" then
    -- Solo Caterpie: [Kakuna Lv10 (evolves at 10, not family), Metapod Lv9 (family)]; the Lua puts Metapod 5 EXP short of
    -- Lv10 at battle start: Metapod becomes Butterfree in ITS slot, Kakuna stays (2026-12-20)
    on = ON and setvar(VAR_SOLO, 10) or ""
    local function tackle(slot) return string.char(0x7B, slot, 0) .. u16(33) end   -- setmonmove (Kakuna/Metapod only know Harden)
    s = give(14, 10) .. give(11, 9) .. on .. tackle(0) .. tackle(1) .. wild(0x120, 2) .. string.char(0x02)
elseif MODE == "catch" then
    on = ON and setvar(VAR_SOLO, 25) or ""
    s = give(25, 50) .. on .. string.char(0x44) .. u16(4) .. u16(10) .. wild(150, 50) .. string.char(0x02)
elseif MODE == "trade" then
    -- an in-game trade through the high-ROM shared subroutine 0x09E9459C (copyvar 8004<-8008, 8005<-800A; special FD / FE;
    -- waitstate; special 0x1AF in the injected tail): party [Bulbasaur, Pidgey], trade 0 for slot 1. Solo on: the received
    -- Pokemon is boxed and the party is [Bulbasaur]; off: it replaces Pidgey in slot 1.
    on = ON and setvar(VAR_SOLO, 1) or ""
    s = give(1, 5) .. give(16, 5) .. on .. setvar(0x8008, 0) .. setvar(0x800A, 1) ..
        string.char(0x04) .. u32(0x09E9459C) .. string.char(0x02)
elseif MODE == "eggcopy" then
    -- the Daycare egg path: GiveEggFromDaycare's Memcpy(&gPlayerParty[5], &egg, 100) literal -> CM_SoloEggCopy. A scripted
    -- callnative stub (in the scene page, after the script) makes that exact call with the Pidgey in slot 1 as the "egg":
    -- Solo on: the copy is boxed and slot 5 stays empty; off: slot 5 gets it (the vanilla Memcpy).
    on = ON and setvar(VAR_SOLO, 1) or ""
    local stubAt = 0x40
    local fn = tonumber(os.getenv("EGGCOPY"))
    -- no BLX on the ARM7TDMI: bl to a `bx r3` thunk (push {r4,lr}; ldr r0/r1/r3; movs r2,#100; bl +2; pop {r4,pc}; bx r3)
    local stub = u16(0xB510) .. u16(0x4804) .. u16(0x4904) .. u16(0x2264) .. u16(0x4B04) .. u16(0xF000) .. u16(0xF801) ..
        u16(0xBD10) .. u16(0x4718) .. u16(0) .. u32(P + 5 * MON) .. u32(P + 1 * MON) .. u32(fn | 1)
    s = give(1, 5) .. give(16, 5) .. on .. string.char(0x23) .. u32(tonumber(os.getenv("SCENE")) + stubAt + 1) ..
        string.char(0x02)
    assert(#s <= stubAt, "scene script grew into the stub")
    s = s .. string.rep("\0", stubAt - #s) .. stub
elseif MODE == "gift" then
    on = ON and setvar(VAR_SOLO, 1) or ""
    -- EGG=1: the second gift is a scripted egg (giveegg, opcode 0x7A + species u16) instead of a Pidgey
    s = give(1, 5) .. on .. (os.getenv("EGG") and (string.char(0x7A) .. u16(16)) or give(16, 5)) .. string.char(0x02)
end

if os.getenv("DUMP_SCRIPT") then
    local t = {}
    for i = 1, #s do t[#t + 1] = string.format("%02x", s:byte(i)) end
    console:log("SCENE_HEX " .. table.concat(t))
    os.exit(0)
end

local function press(k, at, len) keys[#keys + 1] = {k, at, at + (len or 12)} end
local function shot(n) if SHOTS then emu:screenshot(string.format("%s/%s_%s_%05d.png", SHOTS, MODE, n, H.frame())) end end
local function sp(i) return emu:read16(P + i * MON + 0x20) end
local function exp(i) return emu:read32(P + i * MON + 0x24) end
local function lvl(i) return emu:read8(P + i * MON + 0x54) end
local function party()
    local t = {}
    for i = 0, 5 do if sp(i) ~= 0 then t[#t + 1] = sp(i) end end
    return t
end

if os.getenv("PICKER_OPEN") then
    emu:setBreakpoint(function()
        if not pickAt then pickAt = H.frame(); H.log("picker opened at frame " .. pickAt) end
    end, tonumber(os.getenv("PICKER_OPEN")) & ~1)
end
emu:setBreakpoint(function()           -- the vanilla CB2_InitBattle entry: before CM_SoloResetHeap's family copy
    if bf then return end
    bf = H.frame()
    if MODE == "evo" then emu:write32(P + MON + 0x24, 995) end      -- Metapod: Lv10 (Butterfree) is 1,000
    exp0 = {exp(0), exp(1)}
    H.log(string.format("battle start frame %d, party %d, exp before %d / %d", bf, emu:read8(H.gPlayerPartyCount), exp0[1], exp0[2]))
end, 0x0800FD9C)

if os.getenv("PROBE") then            -- debugging aid: log when the end-of-battle tail / the merge run, and the party
    for _, a in ipairs({0x0882F696, 0x08966CCA, 0x088B6014, tonumber(os.getenv("PROBE"))}) do
        emu:setBreakpoint(function() H.log(string.format("probe %08x hit at frame %d, party count %d sp0 %d",
            a, H.frame(), emu:read8(H.gPlayerPartyCount), emu:read16(P + 0x20))) end, a & ~1)
    end
end

local function finish()
    if os.getenv("DUMP") then
        local t = {}
        for i = 0, 47 do t[#t + 1] = string.format("%02x", emu:read8(P + i)) end
        H.log("party bytes " .. table.concat(t) .. string.format("  cb2 %08x", emu:read32(0x030030F4)))
    end
    local p = party()
    H.log("party " .. table.concat(p, ",") .. string.format("  VAR_SOLO %d  VAR_RESULT %d", emu:read16(VSOLO), emu:read16(RESULT)))
    if MODE == "pick" then
        if os.getenv("PREFILL") == "1" then
            H.assertEq("refused (VAR_RESULT 2)", emu:read16(RESULT), 2)
            H.assertEq("party unchanged (the prefilled Pidgey only)", #p == 1 and p[1] == 16 and 1 or 0, 1)
            H.assertEq("VAR_SOLO still 0", emu:read16(VSOLO), 0)
        else
            local want = tonumber(os.getenv("EXPECT_SPECIES"))
            H.assertEq("party = the chosen Pokemon", #p == 1 and p[1] == want and 1 or 0, 1)
            H.assertEq("level 5", lvl(0), 5)
            H.assertEq("VAR_SOLO = the chosen species", emu:read16(VSOLO), want)
        end
    elseif MODE == "two" then
        -- a two-opponent double (user 2026-12-07: a 1-vs-2 double is fine). Solo with one family member: the player's
        -- second battler is absent (CM_SoloBeginFirstTurn), so one Ivysaur fights both trainers; Pidgey never joins.
        local alone, lose = os.getenv("ALONE") ~= nil, os.getenv("LOSE") ~= nil
        H.log(string.format("exp Pidgey %d -> %d, Ivysaur %d -> %d", exp0[1] or -1, exp(0), exp0[2] or -1, exp(1)))
        H.assertTrue("battle was a double", mid and (mid[3] & 1) == 1)
        if ON then
            H.assertEq("player-right battler absent (1-vs-2)", mid and (mid[4] & 4) ~= 0 and 1 or 0, 1)
            H.assertEq("the absent battler has 0 HP", mid and mid[5], 0)
        end
        H.assertEq("battle lead", mid and mid[2], (ON or alone) and 2 or 16)
        H.assertEq("battle outcome (1 won, 2 lost)", outcome, lose and 2 or 1)
        if alone then
            H.assertEq("party after: [Ivysaur]", #p == 1 and p[1] == 2 and 1 or 0, 1)
        else
            H.assertEq("party after: [Pidgey, Ivysaur] in their own slots", #p == 2 and p[1] == 16 and p[2] == 2 and 1 or 0, 1)
            if ON then H.assertEq("Pidgey (not family) gained no exp", exp(0) == exp0[1] and 1 or 0, 1) end
        end
        H.assertEq("VAR_SOLO kept", emu:read16(VSOLO), ON and 1 or 0)
    elseif MODE == "battle" or MODE == "dbl" then
        H.log(string.format("exp Pidgey %d -> %d, Ivysaur %d -> %d", exp0[1] or -1, exp(0), exp0[2] or -1, exp(1)))
        if MODE == "two" then H.assertTrue("battle was a double", mid and (mid[3] & 1) == 1) end
        H.assertEq("party after: [Pidgey, Ivysaur] in their own slots", #p == 2 and p[1] == 16 and p[2] == 2 and 1 or 0, 1)
        H.assertEq("battle party count", mid and mid[1], ON and 1 or 2)
        H.assertEq("battle lead", mid and mid[2], ON and 2 or 16)
        H.assertTrue("exp baseline read from the full party", (exp0[1] or 0) > 0 and (exp0[2] or 0) > 0)
        H.assertEq("Pidgey (not family) gained exp", exp(0) > exp0[1] and 1 or 0, ON and 0 or 1)
        if ON and MODE == "battle" then H.assertEq("Ivysaur (the family) gained exp", exp(1) > exp0[2] and 1 or 0, 1) end
    elseif MODE == "white" then
        -- Solo: the battle party is [Bulbasaur] alone, so its faint LOSES the battle with Pidgey alive; the whiteout then
        -- heals the party. Off: Pidgey is switched in, no whiteout (Bulbasaur stays at 0 HP).
        local hp0, hp1 = emu:read16(P + 0x56), emu:read16(P + MON + 0x56)
        H.log(string.format("hp Bulbasaur %d Pidgey %d ended %s", hp0, hp1, tostring(ended)))
        H.assertEq("battle party count", mid and mid[1], ON and 1 or 2)
        H.assertEq("battle ended", ended and 1 or 0, ON and 1 or 0)
        H.assertEq("whiteout healed Bulbasaur (HP > 0)", hp0 > 0 and 1 or 0, ON and 1 or 0)
        H.assertEq("Pidgey (not family) still alive", hp1 > 0 and 1 or 0, 1)
        H.assertEq("party kept", #p, 2)
    elseif MODE == "evo" then
        H.assertEq("party count", #p, 2)
        H.assertEq("slot 0: Kakuna Lv10 (not family; would evolve at 10)", p[1], 14)
        H.assertEq("slot 1: Metapod -> Butterfree with Solo on; control (Solo off): Kakuna leads, Metapod does not level", p[2], ON and 12 or 11)
    elseif MODE == "catch" then
        H.assertEq("caught (party count)", #p, ON and 2 or 1)
        if ON then H.assertEq("Mewtwo merged into slot 1", p[2], 150) end
    elseif MODE == "trade" then
        H.assertEq("party count (the received Pokemon boxed with Solo on)", #p, ON and 1 or 2)
        H.assertEq("slot 0 kept (Bulbasaur)", p[1], 1)
        if not ON then H.assertTrue("trade replaced Pidgey", p[2] ~= 16 and p[2] ~= nil) end
    elseif MODE == "eggcopy" then
        H.assertEq("slot 5 (the Daycare egg's slot): empty with Solo on, the egg with Solo off", sp(5), ON and 0 or 16)
    elseif MODE == "gift" then
        H.assertEq("party count (the second gift boxed with Solo on)", #p, ON and 1 or 2)
    end
    H.finish()
end

H.onFrame(function(f)
    for _, k in ipairs(keys) do
        if f == k[2] then emu:addKey(k[1]) elseif f == k[3] then emu:clearKey(k[1]) end
    end
    if f == 5 then
        for i = 0, 6 * MON - 1 do emu:write8(P + i, 0) end              -- an empty party, Solo off
        emu:write8(H.gPlayerPartyCount, 0)
        emu:write16(VSOLO, 0)
        if os.getenv("PREFILL") == "1" then                            -- a Pidgey already in the party
            emu:write16(P + 0x20, 16); emu:write8(P + 0x54, 5); emu:write16(P + 0x56, 20)
            emu:write8(H.gPlayerPartyCount, 1)
        end
        -- The scene script lives in ROM (SCENE, written into a test-only copy by run_solo_test.sh): high EWRAM is
        -- overwritten during a battle, so a script there resumes after its waitstate into whatever the battle left
        -- (seen 2026-12-05: a random command then overwrote the party). The script below is only the reference copy.
        local scene = tonumber(os.getenv("SCENE") or "0")
        if scene ~= 0 then
            for i = 1, #s do
                if emu:read8(scene + i - 1) ~= s:byte(i) then H.assertTrue("scene script in ROM matches byte " .. i, false); H.finish() end
            end
            emu:write32(SLOT, scene)
        else
            for i = 1, #s do emu:write8(SCRATCH + i - 1, s:byte(i)) end
            emu:write32(SLOT, SCRATCH)
        end
        emu:write32(CB1, QUEUE)
    end
    if MODE == "pick" then
        if not pickAt then                  -- A through the prompt text and its yes/no (Yes is the default)
            if f > 60 and f % 60 == 0 then press(K.A, f + 1) end
            if f > 3000 then H.assertTrue("picker reached", false); H.finish() end
            return
        end
        if os.getenv("PREFILL") == "1" then        -- refused inside CM_SoloPickerOpen: B through the refusal text
            if f > pickAt + 60 and f < pickAt + 600 and f % 40 == 0 then press(K.B, f + 1) end
            if f == pickAt + 700 then shot("end"); finish() end
            return
        end
        local t0 = pickAt + 60
        for i, k in ipairs(seq) do
            if f == t0 + 30 * i then press(k, f + 1) end
            if SHOTS and f == t0 + 30 * i + 20 then shot("k" .. i) end
        end
        local tEnd = t0 + 30 * (#seq + 1)
        if f > tEnd + 60 and f < tEnd + 600 and f % 40 == 0 then press(K.B, f + 1) end   -- the "Solo Mode is on!" text
        if f == tEnd + 700 then shot("end"); finish() end
        return
    end
    if MODE == "gift" or MODE == "trade" or MODE == "eggcopy" then
        local tend = MODE == "trade" and 9000 or 1000
        if f > 60 and f < tend - 100 and f % 40 == 0 then press(K.B, f + 1); press(K.A, f + 20) end
        if SHOTS and f % 1000 == 500 then shot("f" .. f) end
        if f == tend then finish() end
        return
    end
    if not bf then
        if f > 60 and f < 7500 and f % 60 == 0 then press(K.B, f + 1) end
        if f == 2900 or f == 6900 then shot("stuck") end
        if f > 7000 then H.assertTrue("battle started", false); H.finish() end
        return
    end
    local b = f - bf
    local inBattle = (emu:read8(IN_BATTLE) >> 1) & 1 == 1
    if b > 60 and b < 900 and b % 30 == 0 then press(K.B, f + 1) end   -- intro texts
    if b == 950 then
        mid = {emu:read8(H.gPlayerPartyCount), sp(0), emu:read32(BTF), emu:read8(0x02023D70),
               emu:read16(0x02023BE4 + 2 * 0x58 + 0x28)}   -- gAbsentBattlerFlags, gBattleMons[2].hp (player right)
        H.log(string.format("battle party %d lead %d flags %08x absent %02x hp2 %d", mid[1], mid[2], mid[3], mid[4], mid[5]))
        shot("menu")
    end
    if MODE == "catch" then
        if b == 900 then cb2 = emu:read32(0x030030F4) end
        if cb2 and not bagAt and b > 900 then
            if emu:read32(0x030030F4) ~= cb2 then bagAt = f; H.log("bag opened at frame " .. f)
            elseif b % 120 == 0 then emu:write8(0x02023FF8, 1); press(K.A, f + 1) end
        end
        if bagAt and f == bagAt + 1 then
            press(K.RIGHT, f + 60); press(K.RIGHT, f + 120); press(K.A, f + 300); press(K.A, f + 380)
            for t = f + 800, f + 4000, 80 do press(K.B, t) end
        end
    else
        local dbl = MODE == "two" or MODE == "dbl"
        local lim = dbl and 30000 or 9000
        if b > 950 and b < lim and not ended and (b - 950) % 240 == 0 then
            press(K.A, f + 1); press(K.A, f + 40)
            if dbl then press(K.A, f + 80) end               -- a double asks for the target too
        end
        if b > 1100 and b < lim and b % 40 == (dbl and 30 or 20) and (not dbl or (b - 950) % 240 > 120) then press(MODE == "evo" and K.A or K.B, f) end
        if SHOTS and dbl and b % 2000 == 0 and b < lim then shot("t" .. b) end
    end
    if not ended and b > 1000 and not inBattle then
        ended = f; outcome = emu:read8(0x02023E8A); H.log("battle over at frame " .. f .. " outcome " .. outcome)
        if os.getenv("WATCH") then
            local n = 0
            emu:setWatchpoint(function()
                n = n + 1
                if n <= 3 then H.log(string.format("party write #%d at frame %d pc %08x lr %08x", n, H.frame(),
                    emu:readRegister("pc"), emu:readRegister("lr"))) end
            end, P + 0x20, C.WATCHPOINT_TYPE.WRITE)
        end
    end
    if os.getenv("DUMP") and ended and (f - ended) % 100 == 0 and f - ended <= 1500 then
        H.log(string.format("after +%d: sp0 %04x sp1 %04x count %d cb2 %08x", f - ended, sp(0), sp(1),
            emu:read8(H.gPlayerPartyCount), emu:read32(0x030030F4)))
    end
    if MODE == "white" and not ended and b == 12000 then H.log("timeout (Solo off: the battle goes on)"); finish() end
    if ended and f == ended + (os.getenv("DUMP") and 1600 or (MODE == "white" and 2500) or (MODE == "evo" and 1500) or 400) then shot("end"); finish() end
    if MODE == "catch" and not ended and b == 7000 then finish() end
    if b == 40000 then H.log("timeout"); finish() end
end)
