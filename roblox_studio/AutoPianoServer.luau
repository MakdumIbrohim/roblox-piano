--[[
  Alternatif Native Roblox Studio (Luau): AutoPianoServer.luau
  Letakkan script ini di ServerScriptService pada map Roblox Studio milikmu sendiri.
  Script ini memutar nada langsung lewat SoundService menggunakan rumus PlaybackSpeed = 2 ^ (semitone / 12)
  tanpa perlu simulasi keyboard Windows.
--]]

local SoundService = game:GetService("SoundService")
local Debris = game:GetService("Debris")

-- Ganti dengan Asset ID suara piano nada dasar C4 (MIDI 60) milikmu di Roblox
local BASE_PIANO_SOUND_ID = "rbxassetid://YOUR_C4_PIANO_SOUND_ID"
local BASE_MIDI_NOTE = 60 -- C4

local pianoTemplate = Instance.new("Sound")
pianoTemplate.Name = "AutoPianoTemplate"
pianoTemplate.SoundId = BASE_PIANO_SOUND_ID
pianoTemplate.Volume = 0.6

-- Mainkan satu nada berdasarkan nomor MIDI (36 = C2 .. 96 = C7)
local function playMidiNote(midiNote: number, durationSec: number?, volume: number?)
	local sound = pianoTemplate:Clone()
	local semitoneOffset = midiNote - BASE_MIDI_NOTE
	sound.PlaybackSpeed = 2 ^ (semitoneOffset / 12)
	sound.Volume = volume or 0.6
	sound.Parent = SoundService
	sound:Play()

	local cleanupDelay = math.max(0.5, (durationSec or 0.5) + 1.0)
	Debris:AddItem(sound, cleanupDelay)
end

-- Contoh data lagu sederhana: { {waktu_detik, {daftar_midi_note}, durasi_detik}, ... }
local sampleSong = {
	{ 0.0, { 60, 64, 67 }, 0.8 }, -- Chord C Mayor (C4, E4, G4)
	{ 0.8, { 69 }, 0.4 },         -- A4
	{ 1.2, { 67 }, 0.4 },         -- G4
	{ 1.6, { 65, 69, 72 }, 0.8 }, -- Chord F Mayor (F4, A4, C5)
	{ 2.4, { 64 }, 0.4 },         -- E4
	{ 2.8, { 62 }, 0.4 },         -- D4
	{ 3.2, { 60, 64, 67 }, 1.2 }, -- Chord C Mayor
}

local function playSong(songData)
	local startTime = os.clock()
	for _, event in ipairs(songData) do
		local targetTime = event[1]
		local notes = event[2]
		local duration = event[3]

		local waitTime = (startTime + targetTime) - os.clock()
		if waitTime > 0 then
			task.wait(waitTime)
		end

		for _, midiNote in ipairs(notes) do
			playMidiNote(midiNote, duration, 0.6)
		end
	end
end

-- Jalankan 3 detik setelah server/map dimulai
task.delay(3, function()
	playSong(sampleSong)
end)
