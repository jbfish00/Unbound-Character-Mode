-- Live layer (behaviour cards rounds 3-4, 2026-12-11; tools/tests/run_behaviour_cards_e2e.sh). From the free-roam
-- checkpoint (mk_checkpoint_field.lua) a script is queued through CharacterMode_QueueScriptCb1 (QUEUE_CB1, as in
-- cm_exp_share_party_test.lua): Pikachu L50 lead + Caterpie L5, then a wild Magikarp L2. The RNG (gRngValue 0x03005000)
-- is set to SEED at battle start. gBattleMons 0x02023BE4 (0x58 each), gDisableStructs 0x02023E0C (0x1C each).
-- Ability ids are CFRU's (tools/cfru_donor/include/constants/abilities.h): Anger Point 0xBB, Sticky Hold 0x3C,
-- Shell Armor 0x4B.
--   disable / taunt / encore : the lead's move 1 is forced to Disable (50) / Taunt (269) / Encore (227) until the wild
--            Magikarp's timer nibble (disableTimer +0x0B, encoreTimer +0x0E, tauntTimer +0x13) is set: "TIMER <case> <n>".
--   anger  : the wild Magikarp gets Anger Point and (unless NOSUB) a 200 HP Substitute; the lead Focus Energy + Slash
--            (163, always a crit). 120 frames after the first hit: "ANGER atk stage <n>" (6 = unchanged, 12 = maxed).
--   sticky : the wild Magikarp gets Sticky Hold and a Potion (13); the lead (no item) uses Thief (168), a sure KO.
--            120 frames after it faints: "STICKY wild item <n>" (13 = kept, 0 = taken). ABIL replaces the ability
--            (1 = Stench, no protection); WILD_HP gives the wild mon that much HP so Thief doesn't KO it (read after the hit).
--   explosion : the wild Magikarp (level 50, Attack 40, all four moves Explosion 153) explodes on the lead (Splash,
--            999 HP, Shell Armor: no crit). "EXPLOSION damage <n>": the Gen IV Defense halving roughly doubles it.
--   magicpara : (round 5, 2026-12-21) the lead is paralysed (status1 0x40, re-asserted every frame) with Magic Guard (0x62;
--            ABIL=<id> replaces it) and Tackles a 400 HP wild Magikarp for 4800 frames: "MAGICPARA moves <n>" = PP used.
--            Gen IV Magic Guard is never fully paralysed (every turn uses a move); the control loses turns.
--   magictspk : (round 5) one layer of Toxic Spikes on the player's side (gSideTimers 0x02023DE4 + 10, bits 2-3), the lead Pikachu
--            at 1 HP is knocked out by the wild Magikarp's Tackle, Caterpie switches in with ability ABIL (default Magic Guard 98,
--            poked every frame): 150 frames later "MAGICTSPK poisoned <0|1>" (Gen IV: Magic Guard is not poisoned by the spikes).
--   thrash : (round 5) the lead's move 1 is Thrash (37; PETAL=1: Petal Dance 80) with ONE rampage turn left (status2 MULTIPLETURNS +
--            lock counter 1, poked once), accuracy stage -6 vs the wild's evasion +6 so the last turn usually misses (SEED picks a
--            miss): "THRASH confused <0|1> wildhp <n>" 150 frames after the move: Gen III, a failed last turn ends with no confusion.
--   explsub : (round 5) the lead uses Explosion (153) on a 400 HP wild Magikarp behind a 1 HP Substitute (NOSUB=1: none): 150 frames after
--            the PP is spent "EXPLSUB lead alive <0|1> (hp n)": Gen I, a hit that only breaks the Substitute does not faint the user.
--   brick  : (round 5) the lead's Brick Break (280) vs a Ghost-type wild Magikarp (immune) behind Reflect (gSideStatuses[1] 0x02023DE0 bit 0,
--            timer in gSideTimers 0x02023DE4+12): "BRICK reflect <0|1>" 150 frames after the PP is spent (Gen III: screens break
--            even when the target is immune). NOGHOST=1: a normal hit (probe sanity). MISS=1: accuracy -6 vs evasion +6.
--   illum  : (round 5) the lead has Illuminate (ABIL, default 35). Default: the wild Magikarp's four moves are Sand-Attack (28); at t>900
--            "ILLUM accuracy stage <n>" (6 = unchanged, 5 = lowered). EVA=1: the wild mon's evasion is +6 every frame, the lead Tackles
--            for 2400 frames and "ILLUM misses <n>" = PP spent - hits (Gen IX: Illuminate ignores boosted evasion).
--   switch : (round 5) the player tries to switch to Caterpie whenever the battle menu is up. TRAP=shadow (both have Shadow Tag 23),
--            arena (Ghost-typed lead vs Arena Trap 71), meanlook (Ghost-typed lead, STATUS2_ESCAPE_PREVENTION 0x04000000), plain (no-ability
--            lead vs Shadow Tag), free (nothing): "SWITCH trapped <0|1>" (1 = the lead is still Pikachu at t=2400).
--   run    : (round 5) the same TRAP cases, but the player picks RUN: "RUN trapped <0|1>" (0 = the battle ended). RUNAWAY=1: the lead has
--            Run Away (50). Unbound's RUN, unlike Radical Red's, does test the trapping abilities.
--   intrepid : (round 5) on build/unbound-cm_intrepid.gba / _dauntless.gba (Caterpie's ability slots = 0xEE / 0xEF; the runner writes them)
--            the player switches Pikachu -> Caterpie -> Pikachu -> Caterpie; "INTREPID second entry stage <n>" (Attack, STAT=def: Defense),
--            300 frames after the second entry (native, no once-per-battle flag: 7).
-- WANT_VALUE pins the value. Checks: started+ended, value read, value == WANT_VALUE (CM_EXPECT_CHECKS=3).
local QUEUE = tonumber(os.getenv("QUEUE_CB1"))
local CASE = os.getenv("CASE") or "taunt"
local SEED = tonumber(os.getenv("SEED") or "1")
local NOSUB = (os.getenv("NOSUB") or "") ~= ""
local A = 0
local SCRATCH, SLOT, CB1, INBATTLE = 0x0203FD00, 0x0203B764, 0x030030F0, 0x03003529
local MONS, DS, DSZ = 0x02023BE4, 0x02023E0C, 0x1C
local W = MONS + 0x58
local OFF = {taunt = 0x13, encore = 0x0E, disable = 0x0B}
local MOVE = {taunt = 269, encore = 227, disable = 50, anger = 163, sticky = 168, explosion = 150, magicpara = 33, magictspk = 150, thrash = 37, explsub = 153, brick = 280, illum = 150, switch = 150, run = 150, intrepid = 150}
assert(MOVE[CASE], "CASE must be disable, taunt, encore, anger, sticky, explosion, magicpara, magictspk, thrash, explsub, brick, illum, switch, run or intrepid")
local MENU = CASE == "switch" or CASE == "run" or CASE == "intrepid"
local TRAP = os.getenv("TRAP") or "shadow"
local B, RIGHT, LEFT, UP, DOWN = 1, 4, 5, 6, 7
local pmAt, doneAt, lastSp, entryAt, entries, STOFF = nil, nil, nil, nil, 0, (os.getenv("STAT") == "def" and 0x1A or 0x19)
local function u16(v) return string.char(v & 0xFF, (v >> 8) & 0xFF) end
local s = string.char(0x79) .. u16(25) .. string.char(50) .. u16(0) .. string.rep("\0", 9)   -- givemon Pikachu L50
s = s .. string.char(0x79) .. u16(10) .. string.char(5) .. u16(0) .. string.rep("\0", 9)        -- givemon Caterpie L5
s = s .. string.char(0xB6) .. u16(129) .. string.char(2) .. u16(0)                              -- setwildbattle Magikarp L2
s = s .. string.char(0xB7, 0x27, 0x02)                                                          -- dowildbattle; waitstate; end
local illumHits, illumPrev = 0, false
local f, passes, fails = 0, 0, {}
local battleAt, endAt, done, result, hitAt, fin = nil, nil, false, nil, nil, false
local function log(m) console:log("CARDS " .. m) end
local function check(name, ok)
    if ok then passes = passes + 1 else table.insert(fails, name) end
    log((ok and "PASS " or "FAIL ") .. name)
end
callbacks:add("frame", function()
    f = f + 1
    if f == 5 then
        for i = 1, #s do emu:write8(SCRATCH + i - 1, s:byte(i)) end
        emu:write32(SLOT, SCRATCH); emu:write32(CB1, QUEUE)
    end
    local inb = (emu:read8(INBATTLE) >> 1) & 1 == 1
    if not battleAt and f > 10 and inb then battleAt = f; emu:write32(0x03005000, SEED); log("battle at frame " .. f) end
    if battleAt and not endAt then
        local t = f - battleAt
        if t > 60 and t < ((CASE == "magictspk" or CASE == "explsub" or MENU) and 9000 or 3000) then
            emu:write16(MONS + 0x0C, done and 33 or MOVE[CASE])
            if (CASE ~= "magicpara" and CASE ~= "thrash" and CASE ~= "explsub" and CASE ~= "brick" and CASE ~= "illum") or t == 61 then emu:write8(MONS + 0x24, 35) end
            if done then emu:write16(W + 0x28, 1); if CASE == "brick" then emu:write8(W + 0x21, 0); emu:write8(W + 0x22, 0) end end                                -- card read: end it fast
            if done and MENU then for i = 0, 3 do emu:write16(MONS + 0x0C + 2 * i, 33); emu:write8(MONS + 0x24 + i, 35) end end
            if not done and MENU then
                emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                for i = 0, 3 do emu:write16(W + 0x0C + 2 * i, 150); emu:write8(W + 0x24 + i, 35) end   -- wild: Splash only
                if CASE ~= "intrepid" and emu:read16(MONS) == 25 then
                    emu:write8(MONS + 0x20, TRAP == "shadow" and 23 or (os.getenv("RUNAWAY") and 50 or 1))
                    emu:write8(W + 0x20, (TRAP == "shadow" or TRAP == "plain") and 23 or (TRAP == "arena" and 71 or 1))
                    if TRAP == "arena" or TRAP == "meanlook" then emu:write8(MONS + 0x21, 7); emu:write8(MONS + 0x22, 7) end
                    if TRAP == "meanlook" or TRAP == "meanlook_plain" then emu:write32(MONS + 0x50, emu:read32(MONS + 0x50) | 0x04000000) end
                end
            end
            if not done and not hitAt then
                if CASE == "sticky" then
                    emu:write8(W + 0x20, tonumber(os.getenv("ABIL") or "60")); emu:write16(W + 0x2E, 13); emu:write16(MONS + 0x2E, 0)
                    if os.getenv("WILD_HP") then emu:write16(W + 0x28, tonumber(os.getenv("WILD_HP"))); emu:write16(W + 0x2C, tonumber(os.getenv("WILD_HP"))) end
                elseif CASE == "anger" then
                    emu:write8(W + 0x20, 0xBB)
                    emu:write32(MONS + 0x50, emu:read32(MONS + 0x50) | 0x00100000)       -- lead: STATUS2_FOCUS_ENERGY
                    emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                    if not NOSUB then
                        emu:write32(W + 0x50, emu:read32(W + 0x50) | 0x01000000)         -- STATUS2_SUBSTITUTE
                        emu:write8(DS + DSZ + 0x0A, 200)                                 -- substituteHP
                    end
                elseif CASE == "illum" then
                    emu:write8(MONS + 0x20, tonumber(os.getenv("ABIL") or "35"))
                    if os.getenv("EVA") then
                        emu:write16(MONS + 0x0C, 33); emu:write8(W + 0x1F, 12)
                        if illumPrev and emu:read16(W + 0x28) < 400 then illumHits = illumHits + 1 end
                        emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400); illumPrev = true
                    else
                        for i = 0, 3 do emu:write16(W + 0x0C + 2 * i, 28); emu:write8(W + 0x24 + i, 35) end
                    end
                elseif CASE == "brick" then
                    emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                    if not hitAt then
                        if not os.getenv("NOGHOST") then emu:write8(W + 0x21, 7); emu:write8(W + 0x22, 7) end
                        emu:write32(0x02023DE0, emu:read32(0x02023DE0) | 1); emu:write8(0x02023DE4 + 12, 5)
                        if os.getenv("MISS") then emu:write8(MONS + 0x1E, 0); emu:write8(W + 0x1F, 12) end
                    end
                elseif CASE == "explsub" then
                    emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                    if not NOSUB and not hitAt then
                        emu:write32(W + 0x50, emu:read32(W + 0x50) | 0x01000000)         -- STATUS2_SUBSTITUTE
                        emu:write8(DS + DSZ + 0x0A, 1)                                   -- substituteHP
                    end
                elseif CASE == "thrash" then
                    if os.getenv("PETAL") then emu:write16(MONS + 0x0C, 80) end
                    if t < 100 then
                        emu:write8(MONS + 0x1E, 0); emu:write8(W + 0x1F, 12)              -- lead accuracy -6, wild evasion +6
                        emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                    end
                elseif CASE == "magicpara" then
                    emu:write8(MONS + 0x20, tonumber(os.getenv("ABIL") or "98"))
                    emu:write32(MONS + 0x4C, emu:read32(MONS + 0x4C) | 0x40)           -- status1: paralysis
                    emu:write16(W + 0x28, 400); emu:write16(W + 0x2C, 400)
                elseif CASE == "explosion" and t < 100 then                          -- set once, before turn 1
                    emu:write8(MONS + 0x20, 0x4B)                                        -- lead: Shell Armor
                    emu:write16(MONS + 0x04, 58)                                         -- lead: Defense 58 (the checkpoint's own varies)
                    emu:write16(MONS + 0x28, 999); emu:write16(MONS + 0x2C, 999)
                    emu:write8(W + 0x2A, 50); emu:write16(W + 0x02, 40)                  -- wild: level 50, Attack 40
                    for i = 0, 3 do emu:write16(W + 0x0C + 2 * i, 153); emu:write8(W + 0x24 + i, 5) end
                end
            end
        end
        if not done and t > 60 then
            if CASE == "anger" then
                if not hitAt and ((NOSUB and emu:read16(W + 0x28) < 400) or (not NOSUB and emu:read8(DS + DSZ + 0x0A) < 200)) then hitAt = t end
                if hitAt and t > hitAt + 120 then
                    result = emu:read8(W + 0x19); done = true
                    log(string.format("ANGER atk stage %d (sub hp %d)", result, emu:read8(DS + DSZ + 0x0A)))
                    emu:write32(W + 0x50, emu:read32(W + 0x50) & ~0x01000000)
                end
            elseif CASE == "sticky" then
                if not hitAt and (emu:read16(W + 0x28) == 0 or (os.getenv("WILD_HP") and t > 100 and emu:read16(W + 0x28) < tonumber(os.getenv("WILD_HP")))) then hitAt = t end
                if hitAt and t > hitAt + 120 then
                    result = emu:read16(W + 0x2E); done = true
                    log("STICKY wild item " .. result .. " (lead item " .. emu:read16(MONS + 0x2E) .. ")")
                end
            elseif CASE == "switch" then
                if emu:read16(MONS) ~= 25 then
                    result = 0; done = true; doneAt = t; log("SWITCH trapped 0 (" .. TRAP .. ") species " .. emu:read16(MONS) .. " at t=" .. t)
                elseif t > 2400 then result = 1; done = true; doneAt = t; log("SWITCH trapped 1 (" .. TRAP .. ")") end
            elseif CASE == "run" then
                if t > 120 and not inb then result = 0; done = true; doneAt = t; log("RUN trapped 0 (" .. TRAP .. ") at t=" .. t)
                elseif t > 2400 then result = 1; done = true; doneAt = t; log("RUN trapped 1 (" .. TRAP .. ")") end
            elseif CASE == "intrepid" then
                local sp = emu:read16(MONS)
                if sp ~= lastSp then lastSp = sp; entryAt = t; if sp == 10 then entries = entries + 1 end end
                if sp == 10 and t == entryAt + 300 then
                    log(string.format("INTREPID entry %d stage %d (ability %d)", entries, emu:read8(MONS + STOFF), emu:read8(MONS + 0x20)))
                    if entries >= 2 then result = emu:read8(MONS + STOFF); done = true; doneAt = t; log("INTREPID second entry stage " .. result) end
                end
            elseif CASE == "illum" then
                emu:write8(MONS + 0x20, tonumber(os.getenv("ABIL") or "35"))
                if os.getenv("EVA") then
                    if t > 2400 then result = (35 - emu:read8(MONS + 0x24)) - illumHits; done = true; log("ILLUM misses " .. result .. " (hits " .. illumHits .. ")") end
                elseif t > 900 then
                    result = emu:read8(MONS + 0x1E); done = true; log("ILLUM accuracy stage " .. result)
                end
            elseif CASE == "brick" then
                if not hitAt and emu:read8(MONS + 0x24) < 35 then hitAt = t end
                if hitAt and t > hitAt + 150 then
                    result = emu:read32(0x02023DE0) & 1; done = true
                    log(string.format("BRICK reflect %d (wild hp %d)", result, emu:read16(W + 0x28)))
                end
            elseif CASE == "explsub" then
                if not hitAt and emu:read8(MONS + 0x24) < 35 then hitAt = t end
                if hitAt and t > hitAt + 150 then
                    result = emu:read16(MONS + 0x28) > 0 and 1 or 0; done = true
                    log(string.format("EXPLSUB lead alive %d (hp %d)", result, emu:read16(MONS + 0x28)))
                end
            elseif CASE == "thrash" then
                if not hitAt and emu:read8(MONS + 0x24) < 35 then               -- PP just spent: the rampage is on its last turn
                    hitAt = t; emu:write32(MONS + 0x50, emu:read32(MONS + 0x50) | 0x1400)   -- MULTIPLETURNS + lock counter 1
                end
                if hitAt and t > hitAt + 150 then
                    result = (emu:read32(MONS + 0x50) & 7) ~= 0 and 1 or 0; done = true
                    log(string.format("THRASH confused %d wildhp %d", result, emu:read16(W + 0x28)))
                end
            elseif CASE == "magictspk" then
                local SIDE0 = 0x02023DE4 + 10
                if emu:read16(MONS) == 25 then                                              -- lead still Pikachu: 1 HP, wild Tackle
                    if t < 100 then emu:write16(MONS + 0x28, 1) end; for i = 0, 3 do emu:write16(W + 0x0C + 2 * i, 33); emu:write8(W + 0x24 + i, 35) end
                    emu:write8(SIDE0, (emu:read8(SIDE0) & ~0x0C) | 0x04)                   -- one layer of Toxic Spikes
                elseif not hitAt then
                    hitAt = t; log("switched in species " .. emu:read16(MONS) .. " at t=" .. t)
                end
                if hitAt then
                    emu:write8(MONS + 0x20, tonumber(os.getenv("ABIL") or "98"))
                    if t > hitAt + 150 then
                        local st = emu:read32(MONS + 0x4C)
                        result = (st & 0x88) ~= 0 and 1 or 0; done = true
                        log(string.format("MAGICTSPK poisoned %d (status1 %#x species %d ability %d)", result, st, emu:read16(MONS), emu:read8(MONS + 0x20)))
                    end
                end
            elseif CASE == "magicpara" then
                emu:write32(MONS + 0x4C, emu:read32(MONS + 0x4C) | 0x40); emu:write16(W + 0x28, 400)
                if t % 100 == 0 then emu:write32(0x03005000, SEED * 100003 + t * 7919) end   -- fresh RNG draws every turn (the LCG's low bits cycle)
                if t > 4800 then result = 35 - emu:read8(MONS + 0x24); done = true; log("MAGICPARA moves " .. result) end
            elseif CASE == "explosion" then
                if not hitAt and t > 100 and emu:read16(MONS + 0x28) < 999 then hitAt = t end
                if hitAt and t > hitAt + 120 then
                    result = 999 - emu:read16(MONS + 0x28); done = true
                    log("EXPLOSION damage " .. result .. " (lead def " .. emu:read16(MONS + 0x04) .. ")")
                end
            else
                local b = emu:read8(DS + DSZ + OFF[CASE]) & 0x0F
                if b ~= 0 then result = b; done = true; log("TIMER " .. CASE .. " " .. b .. " (seed " .. SEED .. ")") end
            end
        end
        if (CASE == "magictspk" or CASE == "explsub") and emu:read16(MONS) == 25 and emu:read16(MONS + 0x28) == 0 then   -- fainted lead: party menu, Right to slot 2
            if t % 400 == 20 then emu:addKey(4) elseif t % 400 == 28 then emu:clearKey(4) end
        end
        if MENU and doneAt and t < doneAt + 400 then                        -- back out of the party menu, cursor to FIGHT
            for i, k in ipairs({B, UP, LEFT}) do
                if t % 60 == 20 * (i - 1) then emu:addKey(k) elseif t % 60 == 20 * (i - 1) + 8 then emu:clearKey(k) end
            end
            emu:clearKey(A)
        elseif MENU and not done then
            if emu:read32(0x030030F4) == 0x0811EBA1 then                       -- CB2_UpdatePartyMenu: Right to slot 2, A, A, then B
                pmAt = pmAt or t
                for at, k in pairs({[30] = RIGHT, [70] = A, [110] = A, [300] = B, [340] = B, [380] = B}) do
                    if t - pmAt == at then emu:addKey(k) elseif t - pmAt == at + 8 then emu:clearKey(k) end
                end
            else      -- action menu: B first (leaves the move menu if A landed on FIGHT), then POKeMON = Down + Left, RUN = Down + Right
                pmAt = nil
                local m = t % 200
                for at, k in pairs({[0] = B, [30] = DOWN, [60] = CASE == "run" and RIGHT or LEFT, [90] = A}) do
                    if m == at then emu:addKey(k) elseif m == at + 8 then emu:clearKey(k) end
                end
            end
        elseif t % 40 == 0 then emu:addKey(A) elseif t % 40 == 8 then emu:clearKey(A) end
        if t > 120 and not inb then endAt = f; emu:clearKey(A) end
    end
    if not fin and ((endAt and f == endAt + 30) or f == 12000) then
        fin = true
        check("the battle started and ended", battleAt ~= nil and endAt ~= nil)
        check("the card's value was read in battle", result ~= nil)
        local want = tonumber(os.getenv("WANT_VALUE") or "")
        if want then check(CASE .. " value == " .. want .. " (got " .. tostring(result) .. ")", result == want) end
        local wantn = tonumber(os.getenv("CM_EXPECT_CHECKS") or "3")
        local ran = passes + #fails
        local ok = #fails == 0 and ran == wantn
        log(string.format("RESULT: %s (%d passed, %d failed, %d ran, want %d)", ok and "PASS" or "FAIL", passes, #fails, ran, wantn))
        os.exit(ok and 0 or 1)
    end
end)
