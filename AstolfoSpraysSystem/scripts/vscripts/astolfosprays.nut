::AstolfoSpraysSystem <- {
    nextPlacement = {},
    selectedByUser = {},
    activeByUser = {},

    controlWatcher = null,
    lastControls = {},

    function OnGameEvent_round_start(event) {
        foreach (userid, playback in activeByUser) DestroyPlayback(playback, false)
        activeByUser = {}
        nextPlacement = {}
        if (controlWatcher != null && controlWatcher.IsValid()) return
        controlWatcher = SpawnEntityFromTable("logic_script", { targetname = "astolfo_controls" })
        if (controlWatcher == null || !controlWatcher.ValidateScriptScope()) return
        controlWatcher.GetScriptScope().AstolfoReadControls <- function() {
            ::AstolfoSpraysSystem.ReadControls()
            return 0.1
        }
        AddThinkToEnt(controlWatcher, "AstolfoReadControls")
        printl("[A.S.S.] Silent controls ready")
    },

    function OnGameEvent_player_disconnect(event) {
        if (!("userid" in event)) return
        local userid = event.userid
        StopPlayback(userid)
        if (userid in nextPlacement) delete nextPlacement[userid]
        if (userid in selectedByUser) delete selectedByUser[userid]
        if (userid in lastControls) delete lastControls[userid]
    },

    function ReadControls() {
        for (local player = null; (player = Entities.FindByClassname(player, "player")) != null;) {
            if (IsPlayerABot(player) || NetProps.GetPropInt(player, "m_iTeamNum") != 2) continue
            local userid = player.GetPlayerUserId()
            local index = player.GetEntityIndex()
            local selection = Convars.GetClientConvarValue("ass_req_slot", index)
            local placement = Convars.GetClientConvarValue("ass_req_spray", index)
            local previous = userid in lastControls ? lastControls[userid] : null
            lastControls[userid] <- [selection, placement]
            // Establish a baseline on joins so a request from the previous map is not replayed.
            if (previous == null) continue
            if (selection != null && selection != previous[0] && selection.len() == 2) {
                local action = selection[0]
                if (action >= '1' && action <= '8')
                    HandleCommand(player, "", action - '1', false)
                else if (action == 'f' || action == 'v')
                    HandleCommand(player, action == 'f' ? "!astolfofijo" : "!astolfoanimado",
                                  -1, false)
            }
            if (placement != null && placement != previous[1] && placement.len() == 2) {
                local action = placement[0]
                if (action == 'p' || action == 'f' || action == 'v')
                    HandleCommand(player, action == 'p' ? "!astolfospray" :
                                  (action == 'f' ? "!astolfospray fijo" : "!astolfospray animado"),
                                  -1, true)
            }
        }
    },

    function Cross(a, b) {
        return Vector(a.y * b.z - a.z * b.y,
                      a.z * b.x - a.x * b.z,
                      a.x * b.y - a.y * b.x)
    },

    function TraceSurface(player, start, forward) {
        local trace = { start = start, end = start + forward * 128, ignore = player }
        TraceLine(trace)
        if (!("hit" in trace) || !trace.hit ||
            ("startsolid" in trace && trace.startsolid)) return null
        if ("enthit" in trace && trace.enthit != null &&
            trace.enthit.GetClassname() != "worldspawn") return null
        return trace.pos
    },

    function ReadChatCommand(message) {
        local command = message.tolower()
        // The radial menu appends a numeric tag to chat commands.
        local suffix = command.find(" #")
        if (suffix == null || suffix + 2 >= command.len()) return command
        for (local i = suffix + 2; i < command.len(); i++) {
            if (command[i] < '0' || command[i] > '9') return command
        }
        return command.slice(0, suffix)
    },

    function ReadSlotChoice(playerIndex, slot) {
        local value = Convars.GetClientConvarValue("ass_icon_" + slot, playerIndex)
        if (value != null && value.len() > 0 && value.len() <= 16 &&
            "AstolfoCatalogIndex" in getroottable()) {
            // A VGUI card writes a decimal in the selected frame's interval.
            // Its integer part matches the material preview. Zero means unset.
            local frame = 0
            for (local i = 0; i < value.len(); i++) {
                local ch = value[i]
                if (ch == '.') break
                if (ch < '0' || ch > '9') return null
                frame = frame * 10 + ch - '0'
                if (frame >= ::AstolfoCatalogIndex.len()) return null
            }
            if (frame > 0) return ::AstolfoCatalogIndex[frame]
        }
        return Convars.GetClientConvarValue("ass_slot_" + slot, playerIndex)
    },

    function LoadWheel(player) {
        local identity = player.GetNetworkIDString()
        local file = null
        if (identity != null && identity.len() > 0 && identity != "BOT" &&
            identity != "STEAM_ID_PENDING" && identity != "UNKNOWN") {
            local filename = ""
            for (local i = 0; i < identity.len(); i++) {
                local ch = identity[i]
                if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
                    (ch >= '0' && ch <= '9')) filename += identity.slice(i, i + 1)
                else filename += "_"
            }
            file = "astolfo_wheel_" + filename + ".txt"
        }
        local slots = array(8, "-")
        local saved = file == null ? null : FileToString(file)
        if (saved != null) {
            local values = split(saved, "\n")
            if (values.len() == slots.len()) slots = values
        }
        local changed = false
        local playerIndex = player.GetEntityIndex()
        for (local index = 0; index < slots.len(); index++) {
            local chosen = ReadSlotChoice(playerIndex, index + 1)
            if (chosen == null || chosen.len() == 0 || chosen.len() > 64) continue
            if (chosen != "-" && !("AstolfoSprayPackages" in getroottable() &&
                chosen in ::AstolfoSprayPackages)) continue
            if (chosen != slots[index]) {
                slots[index] = chosen
                changed = true
                printl("[A.S.S.] Slot " + (index + 1) + " -> " + chosen)
            }
        }
        if (changed && file != null) {
            local contents = ""
            foreach (value in slots) contents += value + "\n"
            StringToFile(file, contents)
        }
        return slots
    },

    function OnGameEvent_player_say(event) {
        if (!("text" in event) || !("userid" in event)) return
        local command = ReadChatCommand(event.text)
        local slot = -1
        if (command.len() == 14 && command.slice(0, 13) == "!astolfoslot " &&
            command[13] >= '1' && command[13] <= '8') slot = command[13] - '1'
        local place = command == "!astolfospray" ||
            command == "!astolfospray fijo" || command == "!astolfospray animado"
        if (slot < 0 && !place && command != "!astolfomenu" &&
            command != "!astolfocambiar" && command != "!astolfofijo" &&
            command != "!astolfoanimado") return
        local player = GetPlayerFromUserID(event.userid)
        if (player == null) return
        HandleCommand(player, command, slot, place)
    },

    function HandleCommand(player, command, slot, place) {
        local userid = player.GetPlayerUserId()
        local sprays = []
        if ("AstolfoSprayPackages" in getroottable()) {
            foreach (id, spray in ::AstolfoSprayPackages) {
                if ("version" in spray && spray.version == 1) sprays.append(spray)
            }
            sprays.sort(@(a, b) a.id <=> b.id)
        }
        if (sprays.len() == 0) {
            ClientPrint(player, 3, "[AstolfoSprays] No hay paquetes A.S.S. activos.")
            return
        }
        local selected = userid in selectedByUser ? selectedByUser[userid] : 0
        if (selected >= sprays.len()) selected = 0
        local direct = command == "!astolfofijo" || command == "!astolfospray fijo"
            ? "astolfo.imagen-fija" : command == "!astolfoanimado" ||
            command == "!astolfospray animado" ? "astolfo.ola-ola" : null
        if (slot >= 0) {
            direct = LoadWheel(player)[slot]
            if (direct == "-") {
                ClientPrint(player, 3, "[AstolfoSprays] Slot " + (slot + 1) + " vacio.")
                return
            }
        }
        if (direct != null) {
            local match = -1
            foreach (index, spray in sprays) {
                if (spray.id == direct) match = index
            }
            if (match < 0) {
                ClientPrint(player, 3, "[AstolfoSprays] Ese paquete no esta activo.")
                return
            }
            selected = match
        }
        if (!place) {
            if (command == "!astolfocambiar") selected = (selected + 1) % sprays.len()
            selectedByUser[userid] <- selected
            ClientPrint(player, 3, "[AstolfoSprays] Activo: " + sprays[selected].label)
            if (command == "!astolfomenu") {
                foreach (spray in sprays) ClientPrint(player, 3, " - " + spray.label)
                ClientPrint(player, 3, "!astolfocambiar | !astolfospray")
            }
            return
        }

        if ((userid in nextPlacement && Time() < nextPlacement[userid]) ||
            NetProps.GetPropInt(player, "m_lifeState") != 0 ||
            NetProps.GetPropInt(player, "m_iTeamNum") != 2) return
        printl("[AstolfoSprays] Spray requested")
        PlaceSpray(player, sprays[selected])
    },

    function PlaceSpray(player, spray) {
        local eye = player.EyePosition()
        local view = player.EyeAngles()
        local forward = view.Forward()
        local yaw = view.y * 0.01745329252
        local side = Vector(-sin(yaw), cos(yaw), 0)
        local up = Cross(forward, side)
        local center = TraceSurface(player, eye, forward)
        if (center == null) {
            printl("[AstolfoSprays] Aim at a nearby wall")
            return
        }

        // L4D2 TraceLine does not expose the collision-plane normal.
        local rightHit = TraceSurface(player, eye + side * 4, forward)
        local upHit = TraceSurface(player, eye + up * 4, forward)
        if (rightHit == null || upHit == null ||
            (rightHit - center).Length() > 12 || (upHit - center).Length() > 12) {
            printl("[AstolfoSprays] Aim away from edges or corners")
            return
        }
        local normal = Cross(upHit - center, rightHit - center)
        local length = normal.Length()
        if (length < 1) return
        normal = normal * (1.0 / length)
        local origin = center + normal * 1.5
        local horizontal = sqrt(normal.x * normal.x + normal.y * normal.y)
        // env_sprite_oriented adds 180 degrees to yaw at spawn. Match that
        // reversal in pitch so the texture faces the viewer on floors too.
        local spriteYaw = horizontal < 0.001
            ? view.y - 180.0
            : atan2(normal.y, normal.x) * 57.2957795
        local angles = Vector(
            atan2(normal.z, horizontal) * 57.2957795,
            spriteYaw,
            0
        )
        SpawnPlayback(player.GetPlayerUserId(), spray, origin, angles)
    },

    function SpawnPlayback(userid, spray, origin, angles) {
        // The engine multiplies this scale by the sprite's texture dimensions.
        local scale = spray.scale
        if ("AstolfoCatalogScales" in getroottable() && spray.id in ::AstolfoCatalogScales)
            scale = ::AstolfoCatalogScales[spray.id]

        local mode = "mode" in spray ? spray.mode : "once"
        if (mode == "keep" && !("final_material" in spray && spray.final_material != "")) mode = "once"
        local playback = { mode = mode, spray = spray, sprites = [], speaker = null,
                           finalSprite = null, timer = null }
        foreach (segment in spray.segments) {
            local sprite = SpawnSprite(origin, angles, scale, segment.material, spray.fps)
            if (sprite == null) {
                DestroyPlayback(playback, false)
                printl("[AstolfoSprays] Could not create sprite entity")
                return
            }
            playback.sprites.append(sprite)
        }
        if (mode == "keep") {
            playback.finalSprite = SpawnSprite(origin, angles, scale, spray.final_material, 0)
            if (playback.finalSprite == null) {
                DestroyPlayback(playback, false)
                return
            }
        }
        if (spray.sound != "") {
            playback.speaker = SpawnEntityFromTable("ambient_generic", {
                origin = origin, message = spray.sound, health = 8, radius = 650, spawnflags = 48
            })
            if (playback.speaker == null) {
                DestroyPlayback(playback, false)
                printl("[AstolfoSprays] Could not create sound entity")
                return
            }
        }
        playback.timer = SpawnEntityFromTable("logic_script", { targetname = "astolfo_playback" })
        if (playback.timer == null || !playback.timer.ValidateScriptScope()) {
            DestroyPlayback(playback, false)
            return
        }
        local timer = playback.timer
        timer.GetScriptScope().AstolfoPlaybackTick <- function() {
            ::AstolfoSpraysSystem.AdvancePlayback(userid, timer)
        }
        StopPlayback(userid)
        activeByUser[userid] <- playback
        nextPlacement[userid] <- Time() + 0.35
        StartPlaybackCycle(playback)
        printl("[AstolfoSprays] Spray placed: " + spray.label)
    },

    function SpawnSprite(origin, angles, scale, material, fps) {
        return SpawnEntityFromTable("env_sprite_oriented", {
            targetname = "astolfo_spray_segment", origin = origin, angles = angles,
            model = material, scale = scale, framerate = fps, spawnflags = 0
        })
    },

    function FirePlayback(entity, action, argument = "", delay = 0) {
        if (entity != null && entity.IsValid())
            DoEntFire("!self", action, argument, delay, null, entity)
    },

    function StartPlaybackCycle(playback) {
        local spray = playback.spray
        local elapsed = 0.0
        foreach (index, segment in spray.segments) {
            local sprite = playback.sprites[index]
            FirePlayback(sprite, "ShowSprite", "", elapsed)
            elapsed += spray.fps > 0 ? segment.frames / spray.fps : spray.duration
            FirePlayback(sprite, "HideSprite", "", elapsed)
        }
        FirePlayback(playback.speaker, "StopSound")
        FirePlayback(playback.speaker, "PlaySound")
        if (playback.mode == "keep") FirePlayback(playback.finalSprite, "ShowSprite", "", elapsed)
        FirePlayback(playback.timer, "RunScriptCode", "AstolfoPlaybackTick()",
                     playback.mode == "loop" ? elapsed : elapsed + 0.1)
    },

    function AdvancePlayback(userid, timer) {
        if (!(userid in activeByUser)) return
        local playback = activeByUser[userid]
        if (playback.timer != timer) return
        if (playback.mode == "loop") {
            StartPlaybackCycle(playback)
        } else if (playback.mode == "keep") {
            DestroyPlayback(playback, true)
        } else {
            StopPlayback(userid)
        }
    },

    function StopPlayback(userid) {
        if (!(userid in activeByUser)) return
        local playback = activeByUser[userid]
        delete activeByUser[userid]
        DestroyPlayback(playback, false)
    },

    function DestroyPlayback(playback, keepFinal) {
        FirePlayback(playback.speaker, "StopSound")
        FirePlayback(playback.speaker, "Kill")
        FirePlayback(playback.timer, "Kill")
        foreach (sprite in playback.sprites) FirePlayback(sprite, "Kill")
        playback.sprites = []
        playback.speaker = null
        playback.timer = null
        if (!keepFinal) {
            FirePlayback(playback.finalSprite, "Kill")
            playback.finalSprite = null
        }
    }
}

__CollectEventCallbacks(::AstolfoSpraysSystem, "OnGameEvent_", "GameEventCallbacks",
                        RegisterScriptGameEventListener)
printl("[AstolfoSprays] Ready")
