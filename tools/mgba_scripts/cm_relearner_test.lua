-- Live layer (2026-12-21; tools/tests/run_relearner_e2e.sh): the free Heart Scale relearners. From the free-roam checkpoint a script
-- (written into the test ROM by the runner: a script in EWRAM scratch gets overwritten) is queued: givemon Pikachu L50, lockall, goto GATE (the
-- patched Heart Scale check of the Move Maniac, Crater Town, or his older brother, Battle Frontier). A answers every message and YES;
-- the lesson works when the choose-a-Pokemon party menu opens (gMain.callback2 0x030030F4 == CB2_UpdatePartyMenu 0x0811EBA1).
-- WANT_MENU = 1 / 0. The 0 control is the build as shipped 2026-10-17..12-21: the byte at the ask blanked, so the script just ended.
local QUEUE, SCRIPT, WANT = tonumber(os.getenv("QUEUE_CB1")), tonumber(os.getenv("SCRIPT")), tonumber(os.getenv("WANT_MENU"))
local SLOT, CB1 = 0x0203B764, 0x030030F0
local f, menu = 0, 0
callbacks:add("frame", function()
    f = f + 1
    if f == 5 then emu:write32(SLOT, SCRIPT); emu:write32(CB1, QUEUE) end
    if f > 60 and menu == 0 then if f % 40 == 0 then emu:addKey(0) elseif f % 40 == 8 then emu:clearKey(0) end end
    if menu == 0 and emu:read32(0x030030F4) == 0x0811EBA1 then menu = f end
    if f == 3000 or (menu > 0 and f == menu + 60) then
        local got = menu > 0 and 1 or 0
        if os.getenv("SHOT") then emu:screenshot(os.getenv("SHOT")) end
        console:log(string.format("RELEARNER menu %d (frame %d)", got, menu))
        console:log("RELEARNER RESULT: " .. (got == WANT and "PASS" or "FAIL"))
        os.exit(got == WANT and 0 or 1)
    end
end)
