'use client';

import { useEffect, useState } from 'react';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

export default function Home() {
  const [url, setUrl] = useState('');
  const [job, setJob] = useState(null);
  const [clips, setClips] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [clipCount, setClipCount] = useState('5');
  const [minDuration, setMinDuration] = useState('15');
  const [maxDuration, setMaxDuration] = useState('60');
  const [aspect, setAspect] = useState('9:16');
  const [language, setLanguage] = useState('');
  const [exportUrl, setExportUrl] = useState('');
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    if (!job?.id || ['completed', 'failed', 'cancelled'].includes(job.status)) return;
    const events = new EventSource(`${API}/jobs/${job.id}/events`);
    events.onmessage = (event) => {
      const next = JSON.parse(event.data); setJob(next);
      if (next.status === 'completed') fetch(`${API}/videos/${next.video_id}/clips`).then(r => r.json()).then(setClips);
    };
    events.onerror = () => events.close();
    return () => events.close();
  }, [job?.id, job?.status]);

  async function submit(event) {
    event.preventDefault(); setBusy(true); setError(''); setClips([]);
    try {
      const response = await fetch(`${API}/videos`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url, clip_count: Number(clipCount), min_duration: Number(minDuration), max_duration: Number(maxDuration), aspect_ratio: aspect, language: language || null }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail?.message || data.detail || 'Could not create processing job');
      setJob(data.job);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function upload(event) {
    const file = event.target.files?.[0]; if (!file) return;
    setBusy(true); setError(''); setClips([]);
    try {
      const form = new FormData(); form.append('file', file);
      const params = new URLSearchParams({ clip_count: clipCount, min_duration: minDuration, max_duration: maxDuration, aspect_ratio: aspect, language });
      const response = await fetch(`${API}/videos/upload?${params}`, { method: 'POST', body: form });
      const data = await response.json(); if (!response.ok) throw new Error(data.detail?.message || data.detail || 'Upload failed');
      setJob(data.job);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function exportAll() {
    if (!job?.video_id) return;
    setExporting(true); setExportUrl(''); setError('');
    try {
      const started = await fetch(`${API}/videos/${job.video_id}/export`, { method: 'POST' });
      const result = await started.json(); if (!started.ok) throw new Error(result.detail?.message || 'Could not start export');
      for (let attempt = 0; attempt < 180; attempt += 1) {
        await new Promise(resolve => setTimeout(resolve, 2000));
        const response = await fetch(`${API}/exports/${result.id}`); const state = await response.json();
        if (state.status === 'completed') { setExportUrl(`${API}/exports/${result.id}/download`); return; }
        if (state.status === 'failed') throw new Error('ZIP export failed');
      }
      throw new Error('ZIP export is taking too long; check again later');
    } catch (e) { setError(e.message); } finally { setExporting(false); }
  }

  async function rerender(clipId) {
    try {
      const response = await fetch(`${API}/clips/${clipId}/render`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ aspect_ratio: aspect, captions: true }) });
      const state = await response.json(); if (!response.ok) throw new Error(state.detail || 'Could not start render');
      setJob(state);
    } catch (e) { setError(e.message); }
  }

  return <main className="shell">
    <aside className="sidebar"><div className="brand"><span className="brand-icon">C</span> ClipForge</div><nav><a className="active">✦ &nbsp; Create Shorts</a><a>▦ &nbsp; Projects</a><a>⚙ &nbsp; Settings</a></nav><div className="side-note">Your media stays in your workspace.</div></aside>
    <section className="main"><header><span>Workspace / Create</span><span className="avatar">CF</span></header><div className="content"><div className="eyebrow">AI VIDEO WORKSPACE</div><h1>Make every moment<br/><em>count.</em></h1><p className="intro">Turn a long video into concise, captioned clips ready for your next post.</p>
      <form className="card" onSubmit={submit}><label htmlFor="video-url">Video URL</label><div className="input-row"><input id="video-url" type="url" value={url} onChange={e => setUrl(e.target.value)} placeholder="Paste an authorized YouTube link" required/><button disabled={busy}>{busy ? 'Starting…' : 'Find clips'} <span>→</span></button></div><div className="options"><label>Clip count<select value={clipCount} onChange={e => setClipCount(e.target.value)}>{[3,5,8,10].map(n => <option key={n}>{n}</option>)}</select></label><label>Min seconds<input type="number" min="5" max="180" value={minDuration} onChange={e => setMinDuration(e.target.value)}/></label><label>Max seconds<input type="number" min="10" max="180" value={maxDuration} onChange={e => setMaxDuration(e.target.value)}/></label><label>Format<select value={aspect} onChange={e => setAspect(e.target.value)}><option>9:16</option><option>16:9</option><option>1:1</option></select></label><label>Language<select value={language} onChange={e => setLanguage(e.target.value)}><option value="">Auto detect</option><option value="gu">Gujarati</option><option value="hi">Hindi</option><option value="en">English</option></select></label></div><div className="or"><span/>or upload a video<span/></div><label className="upload">Choose video file<input type="file" accept="video/mp4,video/quicktime,video/x-matroska,video/webm" onChange={upload}/></label><small>MP4, MOV, MKV or WebM · configurable size limit</small></form>
      {error && <div className="error">{error}</div>}
      {job && <section className="status"><div className="status-heading"><div><div className="eyebrow">PROCESSING JOB</div><h2>{job.status === 'completed' ? 'Your clips are ready' : job.status === 'failed' ? 'Processing failed' : 'Finding your best moments'}</h2></div><b>{job.progress}%</b></div><div className="bar"><i style={{ width: `${job.progress}%` }}/></div><p>{job.stage}{job.error ? ` · ${job.error}` : ''}</p>{job.status === 'failed' && <button className="secondary" onClick={() => setJob(null)}>Start a new job</button>}</section>}
      {clips.length > 0 && <section className="results"><h2>Generated clips <span>{clips.length}</span></h2><div className="export-row"><button className="secondary" onClick={exportAll} disabled={exporting}>{exporting ? 'Preparing ZIP…' : 'Export all as ZIP'}</button>{exportUrl && <a href={exportUrl}>Download ZIP</a>}</div><div className="clip-grid">{clips.map(c => <article className="clip" key={c.id}><div className="clip-preview">▶<small>{Math.round(c.end_time-c.start_time)}s</small></div><div className="clip-body"><b>{c.title}</b><p>{c.hook}</p><a href={`${API}/clips/${c.id}/download`}>Download clip ↗</a><button className="text-button" onClick={() => rerender(c.id)}>Render with current format</button></div></article>)}</div></section>}
      <div className="footnote">Use only videos you own or are authorized to process. Source access restrictions are respected.</div>
    </div></section>
  </main>;
}
