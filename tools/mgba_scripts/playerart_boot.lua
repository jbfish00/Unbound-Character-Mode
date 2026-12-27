-- New game (Character Mode and Solo Mode answered No) to free movement in the first room: mk_checkpoint_field.lua's state
-- machine as one function, for the shared player art check (run by tools/player_art/tests/scripts_cfru.lua, PA_BOOT).
return function(L, K)
    local BLOCK = emu:read32(0x09E6FF2C) >> 16 | (emu:read32(0x09E6FF30) & 0xFFFF) << 16       -- the opt-in script, unaligned
    local solo
    for o = 100, 220 do
        if emu:read8(BLOCK + o) == 0x04 and emu:read8(BLOCK + o + 4) == 0x08 and emu:read8(BLOCK + o + 8) == 0x2B
            and emu:read8(BLOCK + o + 9) == 0x01 and emu:read8(BLOCK + o + 10) == 0x00 then solo = BLOCK + o + 5; break end
    end
    local function scripts()
        local t = {emu:read32(0x03000EB8)}
        for i = 0, math.min(emu:read8(0x03000EB0), 20) - 1 do t[#t + 1] = emu:read32(0x03000EBC + 4 * i) end
        return t
    end
    local function at()
        for k, v in ipairs(scripts()) do
            if k > 1 and v == solo then return "solo" end
        end
        for _, v in ipairs(scripts()) do
            if v >= BLOCK and v < BLOCK + 130 then return v - BLOCK end
        end
    end
    local function tap(k) emu:addKey(k); L.wait(12); emu:clearKey(k); L.wait(24) end
    local function free() return emu:read8(0x03000F9C) == 0 and emu:read32(0x030030F4) == 0x080565B5 end
    local t0, seen = L.frame, false
    L.wait(700)
    tap(K.START); tap(K.START)
    while not at() do tap(K.A) end
    while L.frame - t0 < 60000 do
        local w = at()
        if w == "solo" or w == 13 then L.wait(90); tap(K.DOWN); tap(K.A)
        elseif w == 36 then L.wait(90); tap(K.START); tap(K.A)
        elseif not w and free() then
            L.wait(120)
            if free() then return end
        else tap(K.A) end
    end
    error("no free movement")
end
