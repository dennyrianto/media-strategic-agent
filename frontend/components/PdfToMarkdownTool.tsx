import React, { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { FileText, Upload, Loader2, Download, Copy, Check, Sparkles, RotateCcw, AlertTriangle, Info, X } from 'lucide-react';
import { convertPdfToMarkdown, PdfToMarkdownResult } from '../services/geminiService';

const MAX_MB = 20;

const LOADING_MESSAGES = [
  'Opening the PDF...',
  'Checking whether the PDF has real text...',
  'Reading pages (scanned pages can take up to a minute)...',
  'Formatting headings, bullets and tables...',
];

const fileToBase64 = (file: File): Promise<string> =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve((reader.result as string).split(',')[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });

/**
 * Standalone tool: convert a (possibly scanned) PDF brief into Markdown that can be
 * reviewed, edited, downloaded as .md and then uploaded in Step 1.
 * Self-contained: it keeps its own state and does not touch the strategy session.
 */
export const PdfToMarkdownTool: React.FC = () => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<PdfToMarkdownResult | null>(null);
  const [markdown, setMarkdown] = useState('');
  const [isConverting, setIsConverting] = useState(false);
  const [loadingMessage, setLoadingMessage] = useState(LOADING_MESSAGES[0]);
  const [error, setError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [tab, setTab] = useState<'preview' | 'markdown'>('preview');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!isConverting) return;
    let i = 0;
    setLoadingMessage(LOADING_MESSAGES[0]);
    const timer = setInterval(() => {
      i = Math.min(i + 1, LOADING_MESSAGES.length - 1);
      setLoadingMessage(LOADING_MESSAGES[i]);
    }, 3000);
    return () => clearInterval(timer);
  }, [isConverting]);

  const convert = async (pdf: File, method: 'auto' | 'ai' = 'auto') => {
    setError(null);
    if (!pdf.name.toLowerCase().endsWith('.pdf') && pdf.type !== 'application/pdf') {
      setError('Please choose a PDF file.');
      return;
    }
    if (pdf.size > MAX_MB * 1024 * 1024) {
      setError(`This PDF is larger than ${MAX_MB} MB. Compress or split it and try again.`);
      return;
    }
    setIsConverting(true);
    try {
      const res = await convertPdfToMarkdown({
        fileBase64: await fileToBase64(pdf),
        fileName: pdf.name,
        method,
      });
      setFile(pdf);
      setResult(res);
      setMarkdown(res.markdown);
      setTab('preview');
    } catch (err: any) {
      console.error('PDF conversion failed:', err);
      setError(err?.message || 'Failed to convert the PDF. Please try again.');
    } finally {
      setIsConverting(false);
    }
  };

  const handleSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (f) convert(f);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) convert(f);
  };

  const reset = () => {
    setFile(null);
    setResult(null);
    setMarkdown('');
    setError(null);
  };

  // The raw Markdown keeps `<!-- Page N -->` markers (invisible in most viewers, handy for the agent);
  // the preview shows them as a small page divider instead of literal text.
  const previewMarkdown = markdown
    .replace(/^\s*<!--\s*Page\s+1\s*-->/, '*Page 1*\n\n')
    .replace(/<!--\s*Page\s+(\d+)\s*-->/g, '\n\n---\n\n*Page $1*\n\n');

  const downloadName = (file?.name || 'brief.pdf').replace(/\.pdf$/i, '') + '.md';

  const handleDownload = () => {
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = downloadName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setTab('markdown');
      setError('Copy was blocked by the browser. Select the text in the Markdown tab and copy it manually.');
    }
  };

  const errorBox = error && (
    <div className="mb-6 p-4 bg-red-50 border border-red-200 text-red-800 rounded-xl text-sm flex items-start gap-3">
      <AlertTriangle size={18} className="shrink-0 text-red-600 mt-0.5" />
      <div className="flex-1">
        <p className="font-semibold">Unable to convert this PDF</p>
        <p className="text-red-700 text-xs mt-0.5">{error}</p>
      </div>
      <button type="button" onClick={() => setError(null)} className="text-red-500 hover:text-red-700" title="Dismiss">
        <X size={14} />
      </button>
    </div>
  );

  // ---- Upload view ----
  if (!result) {
    return (
      <div className="h-full overflow-y-auto">
        <div className="max-w-3xl mx-auto pb-10">
          <h2 className="text-3xl font-kufam font-bold text-slate-900 flex items-center gap-3 mb-2">
            <FileText className="text-indigo-600" size={30} /> PDF to Markdown
          </h2>
          <p className="text-slate-600 mb-8 max-w-2xl">
            Turn a brief PDF, including scanned pages and scanned slides, into clean Markdown. Check it,
            fix anything wrong, download the <b>.md</b> file, then upload it in Step 1.
          </p>

          {errorBox}

          {isConverting ? (
            <div className="bg-white border border-slate-200 rounded-2xl p-16 flex flex-col items-center text-center shadow-sm">
              <Loader2 size={40} className="text-indigo-600 animate-spin mb-5" />
              <p className="font-semibold text-slate-900">{loadingMessage}</p>
              <p className="text-xs text-slate-500 mt-2">{file?.name}</p>
            </div>
          ) : (
            <div
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
              onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
              onDrop={handleDrop}
              className={`border-2 border-dashed rounded-2xl p-16 flex flex-col items-center justify-center text-center cursor-pointer transition-all duration-300 group
                ${isDragging
                  ? 'border-blue-600 bg-blue-50 shadow-xl'
                  : 'border-slate-300 bg-white hover:border-blue-500 hover:bg-blue-50/30 hover:shadow-xl'}`}
            >
              <div className={`w-20 h-20 rounded-full flex items-center justify-center mb-6 transition-all duration-300
                ${isDragging ? 'bg-blue-600 text-white' : 'bg-blue-50 text-blue-600 group-hover:bg-blue-600 group-hover:text-white'}`}>
                <Upload size={36} />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">
                {isDragging ? 'Drop the PDF to convert' : 'Upload a PDF'}
              </h3>
              <p className="text-slate-500 max-w-sm">
                Drag & drop or click to browse.<br />Up to {MAX_MB} MB and 30 pages.
              </p>
              <input ref={fileInputRef} type="file" accept=".pdf,application/pdf" onChange={handleSelect} className="hidden" />
            </div>
          )}
        </div>
      </div>
    );
  }

  // ---- Result view ----
  const usedAi = result.method === 'ai';
  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap justify-between items-start gap-4 mb-5">
        <div>
          <h2 className="text-3xl font-kufam font-bold text-slate-900 flex items-center gap-3">
            <FileText className="text-indigo-600" size={30} /> PDF to Markdown
          </h2>
          <p className="text-slate-600 mt-1 text-sm">
            <span className="font-semibold text-slate-800">{file?.name}</span>
            {' · '}{result.pages} page{result.pages === 1 ? '' : 's'}
            {' · '}
            <span className={`font-semibold ${usedAi ? 'text-amber-700' : 'text-emerald-700'}`}>
              {usedAi ? 'Read by AI' : 'Exact text'}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleDownload}
            className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold shadow-md flex items-center gap-2 transition-colors"
          >
            <Download size={16} /> Download .md
          </button>
          <button
            type="button"
            onClick={handleCopy}
            className="px-4 py-2 bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 rounded-lg text-sm font-semibold flex items-center gap-2 transition-colors"
          >
            {copied ? <Check size={16} className="text-emerald-600" /> : <Copy size={16} />} {copied ? 'Copied' : 'Copy'}
          </button>
          {!usedAi && file && (
            <button
              type="button"
              disabled={isConverting}
              onClick={() => convert(file, 'ai')}
              title="Use this if the result looks wrong, for example scrambled columns"
              className="px-4 py-2 bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 rounded-lg text-sm font-semibold flex items-center gap-2 transition-colors disabled:opacity-60"
            >
              {isConverting ? <Loader2 size={16} className="animate-spin" /> : <Sparkles size={16} />} Re-read with AI
            </button>
          )}
          <button
            type="button"
            onClick={reset}
            className="px-4 py-2 bg-white hover:bg-slate-50 text-slate-600 border border-slate-200 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors"
          >
            <RotateCcw size={16} /> Convert another
          </button>
        </div>
      </div>

      {errorBox}

      {isConverting && (
        <div className="mb-4 p-3.5 rounded-xl border border-indigo-200 bg-indigo-50 text-indigo-900 text-sm flex items-center gap-3">
          <Loader2 size={16} className="animate-spin shrink-0" /> {loadingMessage}
        </div>
      )}

      {result.notes.length > 0 && (
        <div className={`mb-4 p-3.5 rounded-xl border text-sm flex items-start gap-3
          ${usedAi || result.notes.some(n => n.startsWith('Warning'))
            ? 'bg-amber-50 border-amber-200 text-amber-900'
            : 'bg-emerald-50 border-emerald-200 text-emerald-900'}`}>
          <Info size={16} className="shrink-0 mt-0.5" />
          <div className="space-y-1">
            {result.notes.map((n, i) => <p key={i}>{n}</p>)}
          </div>
        </div>
      )}

      <div className="flex gap-1 mb-3 border-b border-slate-200">
        {(['preview', 'markdown'] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`px-4 py-2 text-sm font-semibold -mb-px border-b-2 transition-colors
              ${tab === t ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            {t === 'preview' ? 'Preview' : 'Markdown (editable)'}
          </button>
        ))}
      </div>

      <div className="flex-1 min-h-0">
        {tab === 'preview' ? (
          <div className="h-full overflow-y-auto bg-white border border-slate-200 rounded-2xl p-10 prose prose-slate max-w-none shadow-sm custom-markdown">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{previewMarkdown}</ReactMarkdown>
          </div>
        ) : (
          <textarea
            value={markdown}
            onChange={(e) => setMarkdown(e.target.value)}
            spellCheck={false}
            className="w-full h-full resize-none bg-white border border-slate-200 rounded-2xl p-6 font-mono text-[13px] leading-relaxed text-slate-800 shadow-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
          />
        )}
      </div>
    </div>
  );
};
