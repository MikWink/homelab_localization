'use strict';

(() => {
  const percent = value => Math.max(0, Math.min(100, (value + 127) / 127 * 100));
  function signalBar(rssi, threshold = null) {
    const valid = Number.isFinite(rssi), hasThreshold = Number.isFinite(threshold);
    const root = document.createElement('div'); root.className = 'signal';
    const label = document.createElement('div'); label.className = 'signal-label';
    label.textContent = valid ? `${rssi} dBm${hasThreshold ? (rssi >= threshold ? ' · Schwelle erreicht' : ' · unter Schwelle') : ''}` : 'Keine aktuelle Messung';
    const track = document.createElement('div'); track.className = 'signal-track';
    if (hasThreshold) {
      track.style.background = `linear-gradient(to right, #702f3c ${percent(threshold)}%, #205c49 ${percent(threshold)}%)`;
      const marker = document.createElement('div'); marker.className = 'signal-marker'; marker.style.left = `${percent(threshold)}%`;
      track.append(marker);
    }
    if (valid) {
      const fill = document.createElement('div'); fill.className = 'signal-fill ' + (hasThreshold ? (rssi >= threshold ? 'good' : 'weak') : 'neutral');
      fill.style.width = `${percent(rssi)}%`; track.append(fill);
    }
    const scale = document.createElement('div'); scale.className = 'signal-scale';
    scale.textContent = hasThreshold ? `−127 dBm · Schwelle ${threshold} dBm · 0 dBm` : '−127 dBm · 0 dBm';
    root.append(label, track, scale);
    return root;
  }
  function iconButton(symbol, label) {
    const button = document.createElement('button'); button.type = 'button'; button.className = 'secondary icon-button';
    button.textContent = symbol; button.title = label; button.setAttribute('aria-label', label);
    return button;
  }
  if (typeof module !== 'undefined') module.exports = {percent, signalBar, iconButton};
  if (typeof window !== 'undefined') window.signalUI = {signalBar, iconButton};
})();