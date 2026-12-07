dofile("data/scripts/lib/mod_settings.lua")

-- Declared settings: "mode" and "play_course". Rooms, courses and blueprints are stored
-- by the editor under private ModSetting keys (noita_rl.room_*, noita_rl.course_saved_*,
-- noita_rl.editor_*), which mod_settings_update never touches.
local mod_id = "noita_rl"
-- Courses in the repository, bundled by `noita-rl install-mod`.
pcall(dofile, "mods/noita_rl/files/shared_courses.lua")

local function short(rooms)
	local text = table.concat(rooms, " > ")
	if #text > 48 then text = string.sub(text, 1, 45) .. "..." end
	return #rooms .. " rooms: " .. text
end

-- Courses saved in the editor that aren't in the repository yet (noita_rl.course_saved_<name>).
local function saved_courses()
	local found = {}
	local ok = pcall(function()
		for i = 0, ModSettingGetCount() - 1 do
			local key = ModSettingGetAtIndex(i)
			if key and string.sub(key, 1, 22) == "noita_rl.course_saved_" then
				local rooms = {}
				for id in string.gmatch(tostring(ModSettingGet(key) or ""), "[^,]+") do table.insert(rooms, id) end
				if #rooms > 0 then table.insert(found, {name = string.sub(key, 23), rooms = rooms}) end
			end
		end
	end)
	if not ok then return {} end
	table.sort(found, function(a, b) return a.name < b.name end)
	return found
end

-- Every course you can pick: {value, label}.
local function course_choices()
	local choices = {}
	for _, course in ipairs(NOITA_RL_SHARED_COURSES or {}) do
		table.insert(choices, {"repo:" .. course.name, course.name .. "  (" .. short(course.rooms) .. ")"})
	end
	for _, course in ipairs(saved_courses()) do
		table.insert(choices, {"saved:" .. course.name, course.name .. "  (saved, not in repo yet; " .. short(course.rooms) .. ")"})
	end
	return choices
end

-- Click: next course. Right-click: previous.
local function course_ui(mod_id, gui, in_main_menu, im_id, setting)
	local key = mod_setting_get_id(mod_id, setting)
	local value = tostring(ModSettingGetNextValue(key) or "")
	if string.sub(value, 1, 7) == "shared:" then value = "repo:" .. string.sub(value, 8) end
	local choices = course_choices()
	local current = nil
	for i, choice in ipairs(choices) do
		if choice[1] == value then current = i end
	end
	local label
	if current then
		label = choices[current][2]
	elseif #choices == 0 then
		label = "none yet: save one in the editor, then run noita-rl install-mod"
	else
		label = "click to choose"
	end
	local clicked, right_clicked = GuiButton(gui, im_id, mod_setting_group_x_offset, 0, setting.ui_name .. ": " .. label)
	if (clicked or right_clicked) and #choices > 0 then
		local step = clicked and 1 or -1
		local next_index = current and ((current - 1 + step) % #choices + 1) or 1
		ModSettingSetNextValue(key, choices[next_index][1], false)
	end
	mod_setting_tooltip(mod_id, gui, in_main_menu, setting)
end

mod_settings_version = 2
mod_settings = {
	{
		id = "mode",
		ui_name = "Mode",
		ui_description = "Room editor: build rooms and courses.\n"
			.. "Human: play the course chosen below, without the editor.\n"
			.. "RL agent: the Python agent drives the game.",
		value_default = "editor",
		values = { { "editor", "Room editor" }, { "human", "Human" }, { "agent", "RL agent" } },
		scope = MOD_SETTING_SCOPE_NEW_GAME,
	},
	{
		id = "play_course",
		ui_name = "Course to play",
		ui_description = "Course for Human and RL agent modes: courses from the repository,\n"
			.. "then ones you saved that aren't in the repository yet.\n"
			.. "Click for the next saved course, right-click for the previous one.",
		value_default = "",
		ui_fn = course_ui,
		scope = MOD_SETTING_SCOPE_NEW_GAME,
	},
	{
		id = "agent_overlay",
		ui_name = "Agent overlay",
		ui_description = "RL agent mode: show the sensor readout, ray hits, goal and enemies.\n"
			.. "The telemetry strip Python reads is always drawn. Numpad * toggles this in game.",
		value_default = true,
		scope = MOD_SETTING_SCOPE_RUNTIME,
	},
}

function ModSettingsUpdate(init_scope)
	mod_settings_update(mod_id, mod_settings, init_scope)
end

function ModSettingsGuiCount()
	return mod_settings_gui_count(mod_id, mod_settings)
end

function ModSettingsGui(gui, in_main_menu)
	mod_settings_gui(mod_id, mod_settings, gui, in_main_menu)
end
