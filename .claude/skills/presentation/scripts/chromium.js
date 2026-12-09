// Resolve a Chromium-based browser: $CHROME_PATH / $CHROMIUM_PATH, the Claude Code remote env,
// then Chrome, Edge or Chromium where Windows, macOS and Linux install them.
// Returns undefined to let playwright-core use its own download (npx playwright install chromium).
const fs = require('fs'), path = require('path'), os = require('os');
const { execSync } = require('child_process');

module.exports = function chromiumPath() {
  const env = process.env.CHROME_PATH || process.env.CHROMIUM_PATH;
  if (env && fs.existsSync(env)) return env;
  const cands = [];
  for (const root of ['/opt/pw-browsers', path.join(os.homedir(), '.cache/ms-playwright')]) {
    if (!fs.existsSync(root)) continue;
    for (const d of fs.readdirSync(root).filter(d => d.startsWith('chromium-')).sort().reverse()) {
      cands.push(path.join(root, d, 'chrome-linux/chrome'));
    }
  }
  if (process.platform === 'win32') {
    for (const base of [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)'], process.env.LOCALAPPDATA].filter(Boolean)) {
      cands.push(path.join(base, 'Google/Chrome/Application/chrome.exe'),
                 path.join(base, 'Microsoft/Edge/Application/msedge.exe'),
                 path.join(base, 'Chromium/Application/chrome.exe'));
    }
  } else if (process.platform === 'darwin') {
    for (const app of ['Google Chrome', 'Chromium', 'Microsoft Edge']) {
      cands.push(`/Applications/${app}.app/Contents/MacOS/${app}`);
    }
  } else {
    for (const name of ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge']) {
      try { cands.push(execSync(`command -v ${name}`, { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()); } catch (e) { /* not installed */ }
    }
  }
  return cands.find(p => p && fs.existsSync(p));
};
