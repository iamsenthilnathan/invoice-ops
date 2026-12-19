import { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Maximize2,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

export interface ActiveEvidenceRef {
  field: string;
  pageNumber: number | null;
  excerpt: string;
}

interface PdfInspectorProps {
  documentUrl: string;
  fileName: string;
  targetPage: number | null;
  activeEvidence: ActiveEvidenceRef | null;
  onClearEvidence: () => void;
  accessibleTextLines?: string[];
}

export function PdfInspector({
  documentUrl,
  fileName,
  targetPage,
  activeEvidence,
  onClearEvidence,
  accessibleTextLines = [],
}: PdfInspectorProps) {
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pdfDocRef = useRef<pdfjsLib.PDFDocumentProxy | null>(null);

  const [numPages, setNumPages] = useState(0);
  const [pageNumber, setPageNumber] = useState(1);
  const [scale, setScale] = useState(1.0);
  const [fitToWidth, setFitToWidth] = useState(true);
  const [showTextAlt, setShowTextAlt] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [renderTick, setRenderTick] = useState(0);

  // Load PDF document via fetch -> ArrayBuffer with 12s timeout guard
  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => {
      if (!cancelled) {
        controller.abort();
        setError('Document loading timed out. Retry or open the PDF directly.');
        setLoading(false);
      }
    }, 12000);

    setLoading(true);
    setError(null);
    setNumPages(0);
    setPageNumber(1);

    fetch(documentUrl, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) {
          throw new Error(`Failed to fetch PDF (HTTP ${res.status})`);
        }
        return res.arrayBuffer();
      })
      .then((data) => {
        if (cancelled) return null;
        return pdfjsLib.getDocument({ data, useSystemFonts: true }).promise;
      })
      .then((doc) => {
        if (!doc) return;
        window.clearTimeout(timeoutId);
        if (cancelled) {
          doc.destroy();
          return;
        }
        pdfDocRef.current = doc;
        setNumPages(doc.numPages);
        setLoading(false);
        setRenderTick((t) => t + 1);
      })
      .catch((err: unknown) => {
        window.clearTimeout(timeoutId);
        if (cancelled) return;
        const msg = err instanceof Error ? err.message : 'Unable to load PDF document.';
        setError(msg);
        setLoading(false);
      });

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
      controller.abort();
      if (pdfDocRef.current) {
        pdfDocRef.current.destroy();
        pdfDocRef.current = null;
      }
    };
  }, [documentUrl, reloadNonce]);

  // Jump to source page when evidence item is clicked
  useEffect(() => {
    if (targetPage && targetPage >= 1 && targetPage <= numPages) {
      setPageNumber(targetPage);
    }
  }, [targetPage, numPages]);

  // Re-fit when container resizes
  useEffect(() => {
    if (!fitToWidth || !viewportRef.current) return;
    const ro = new ResizeObserver(() => setRenderTick((t) => t + 1));
    ro.observe(viewportRef.current);
    return () => ro.disconnect();
  }, [fitToWidth]);

  // Render active page to canvas
  useEffect(() => {
    const doc = pdfDocRef.current;
    const canvas = canvasRef.current;
    const vpEl = viewportRef.current;
    if (!doc || !canvas || !vpEl || numPages === 0 || loading) return;

    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;

    doc.getPage(pageNumber).then((page) => {
      if (cancelled) return;
      const baseViewport = page.getViewport({ scale: 1.0 });
      let effectiveScale = scale;
      if (fitToWidth) {
        const availableWidth = Math.max(240, vpEl.clientWidth - 36);
        effectiveScale = Math.min(2.2, availableWidth / baseViewport.width);
      }

      const dpr = window.devicePixelRatio || 1;
      const viewport = page.getViewport({ scale: effectiveScale });
      canvas.width = Math.floor(viewport.width * dpr);
      canvas.height = Math.floor(viewport.height * dpr);
      canvas.style.width = `${Math.floor(viewport.width)}px`;
      canvas.style.height = `${Math.floor(viewport.height)}px`;

      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      renderTask = page.render({ canvasContext: ctx, viewport });
      renderTask.promise.catch(() => {
        // Ignore cancellation errors on rapid page/zoom changes
      });
    });

    return () => {
      cancelled = true;
      if (renderTask) {
        renderTask.cancel();
      }
    };
  }, [pageNumber, scale, fitToWidth, numPages, loading, renderTick]);

  const handleZoomOut = () => {
    setFitToWidth(false);
    setScale((s) => Math.max(0.5, Number((s - 0.15).toFixed(2))));
  };

  const handleZoomIn = () => {
    setFitToWidth(false);
    setScale((s) => Math.min(2.2, Number((s + 0.15).toFixed(2))));
  };

  return (
    <div className="pdf-pane" aria-label={`PDF document viewer for ${fileName}`}>
      <div className="pdf-toolbar">
        <div className="pdf-toolbar-group">
          <button
            type="button"
            className="icon-btn"
            disabled={pageNumber <= 1 || loading}
            onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            aria-label="Previous page"
          >
            <ChevronLeft size={16} strokeWidth={1.65} />
          </button>
          <span className="pdf-meta-text">
            {numPages > 0 ? `${pageNumber} / ${numPages}` : '—'}
          </span>
          <button
            type="button"
            className="icon-btn"
            disabled={pageNumber >= numPages || loading}
            onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
            aria-label="Next page"
          >
            <ChevronRight size={16} strokeWidth={1.65} />
          </button>
        </div>

        <div className="pdf-toolbar-group">
          <button
            type="button"
            className="icon-btn"
            disabled={loading}
            onClick={handleZoomOut}
            aria-label="Zoom out"
          >
            <ZoomOut size={15} strokeWidth={1.65} />
          </button>
          <button
            type="button"
            className="icon-btn"
            disabled={loading}
            onClick={handleZoomIn}
            aria-label="Zoom in"
          >
            <ZoomIn size={15} strokeWidth={1.65} />
          </button>
          <button
            type="button"
            className="pdf-fit-btn"
            onClick={() => {
              setShowTextAlt(false);
              setFitToWidth(true);
              setRenderTick((t) => t + 1);
            }}
            title="Fit PDF page to panel width"
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <Maximize2 size={12} strokeWidth={1.75} />
              Fit width
            </span>
          </button>
          {accessibleTextLines.length > 0 && (
            <button
              type="button"
              className="pdf-fit-btn"
              aria-pressed={showTextAlt}
              onClick={() => setShowTextAlt((v) => !v)}
              title="Toggle accessible extracted text alternative"
              style={
                showTextAlt
                  ? { background: 'var(--color-text-primary)', color: '#FFFFFF', borderColor: 'var(--color-text-primary)' }
                  : undefined
              }
            >
              {showTextAlt ? 'PDF' : 'Text'}
            </button>
          )}
        </div>
      </div>

      {activeEvidence && (
        <div className="pdf-evidence-banner" role="status">
          <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            <strong>{activeEvidence.field}</strong>
            {activeEvidence.pageNumber ? ` (p.${activeEvidence.pageNumber})` : ''}: &ldquo;
            {activeEvidence.excerpt}&rdquo;
          </span>
          <button
            type="button"
            className="icon-btn"
            style={{ width: 22, height: 22 }}
            onClick={onClearEvidence}
            aria-label="Dismiss evidence excerpt"
          >
            <X size={13} strokeWidth={2} />
          </button>
        </div>
      )}

      <div className="pdf-viewport" ref={viewportRef}>
        {showTextAlt ? (
          <div
            role="region"
            aria-label="Accessible extracted invoice text"
            style={{
              width: '100%',
              background: '#FFFFFF',
              border: '1px solid var(--color-border)',
              borderRadius: 8,
              padding: 16,
              fontSize: 13,
              lineHeight: 1.6,
              color: 'var(--color-text-primary)',
            }}
          >
            {accessibleTextLines.map((ln, idx) => (
              <div key={idx} style={{ padding: '4px 0', borderBottom: '1px solid var(--color-surface-selected)' }}>
                {ln}
              </div>
            ))}
          </div>
        ) : (
          <>
            {loading && (
              <div className="state-center">
                <p className="state-desc">Loading document…</p>
              </div>
            )}
            {error && !loading && (
              <div className="state-center">
                <AlertCircle size={22} strokeWidth={1.65} color="var(--color-rejected)" />
                <p className="state-title">Unable to display PDF</p>
                <p className="state-desc">{error}</p>
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setReloadNonce((n) => n + 1)}
                  >
                    Retry
                  </button>
                  <a
                    href={documentUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-secondary"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: 5, textDecoration: 'none' }}
                  >
                    Open PDF
                    <ExternalLink size={13} strokeWidth={1.75} />
                  </a>
                </div>
              </div>
            )}
            <div
              className="pdf-canvas-wrap"
              style={{ display: loading || error ? 'none' : 'block' }}
            >
              <canvas ref={canvasRef} aria-label={`Page ${pageNumber} of ${fileName}`} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}
