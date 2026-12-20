// electron/ipc/handlers.js
// Registers IPC handlers for the renderer process, including database, OBS, and transcription control.

const { openBibleDatabase } = require('../database/database');
const { createTranscriptProcessor } = require('../services/transcriptProcessor');
const { createObsClient } = require('../obs/obsClient');
const { start, stop, getStatus, getAudioDevices, validateGroqKey } = require('../whisper/whisperService');

function registerHandlers(ipcMain, electronApp) {
  const userDataPath = electronApp.getPath('userData');
  const db = openBibleDatabase(userDataPath);
  const transcripts = createTranscriptProcessor(db);
  const obs = createObsClient(userDataPath);

  // Status handler – reflects live database verse count, whisper service state, and OBS connection
  ipcMain.handle('app:get-status', () => {
    let dbStatus = 'Ready';
    try {
      const count = db.prepare('SELECT COUNT(*) AS count FROM verses').get()?.count || 0;
      dbStatus = `Ready (KJV - ${count.toLocaleString()} verses)`;
    } catch {
      dbStatus = 'Ready (KJV)';
    }

    const obsStatus = obs.getStatus();
    return {
      database: dbStatus,
      transcription: getStatus().running ? 'Running' : 'Stopped',
      obs: obsStatus.connected ? 'Connected' : 'Not connected'
    };
  });

  // Expose environment GROQ_API_KEY if configured
  ipcMain.handle('app:get-env-key', () => process.env.GROQ_API_KEY || '');

  ipcMain.handle('transcript:process', (_event, text) => transcripts.process(text));

  // Reset context manually or when new service session starts
  ipcMain.handle('reference:reset-context', () => {
    transcripts.reset();
    return { reset: true };
  });

  // OBS actions and configuration
  ipcMain.handle('obs:display-verse', (_event, verse, config) => obs.displayVerse(verse, config));
  ipcMain.handle('obs:clear-display', (_event, sourceName) => obs.clearDisplay(sourceName));
  ipcMain.handle('obs:test-connection', (_event, config) => obs.testConnection(config));
  ipcMain.handle('obs:get-settings', () => obs.getSettings());
  ipcMain.handle('obs:save-settings', (_event, config) => obs.saveSettings(config));
  ipcMain.handle('obs:get-status', () => obs.getStatus());

  // Transcription service controls
  ipcMain.handle('transcription:start', (_event, config) => {
    transcripts.reset();
    return start(config);
  });
  ipcMain.handle('transcription:stop', () => stop());
  ipcMain.handle('transcription:status', () => getStatus());
  ipcMain.handle('transcription:get-audio-devices', () => getAudioDevices());
  ipcMain.handle('transcription:validate-groq-key', (_event, apiKey) => validateGroqKey(apiKey));
}

module.exports = { registerHandlers };
