import { useEffect, useRef, useState } from 'react';
import { AlertCircle, FileText, Trash2, Upload, X } from 'lucide-react';
import { api } from '../services/api';
import { formatFileSize } from '../utils/format';

const MAX_SIZE_BYTES = 20 * 1024 * 1024; // 20 MB — matches backend constraint

interface UploadDialogProps {
  open: boolean;
  onClose: () => void;
  onUploadAccepted: (runId: number) => void;
}

export function UploadDialog({ open, onClose, onUploadAccepted }: UploadDialogProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const submittingRef = useRef(false);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [samples, setSamples] = useState<{ file_name: string; label: string; description: string }[]>([]);

  useEffect(() => {
    if (!open) return;
    api.listSamples().then(setSamples).catch(() => setSamples([]));
  }, [open]);

  // Focus management & Escape dismissal
  useEffect(() => {
    if (!open) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !submittingRef.current) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      previousFocusRef.current?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  const validateFile = (file: File): string | null => {
    if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
      return 'Only PDF documents (.pdf) are supported. Please select a valid vendor invoice PDF.';
    }
    if (file.size === 0) {
      return 'This file is empty. Please choose a readable PDF invoice.';
    }
    if (file.size > MAX_SIZE_BYTES) {
      return `File size (${formatFileSize(file.size)}) exceeds the 20 MB limit. Compress or split the PDF and try again.`;
    }
    return null;
  };

  const handleFilePick = (file: File | null) => {
    if (!file) return;
    const validationErr = validateFile(file);
    if (validationErr) {
      setError(validationErr);
      setSelectedFile(null);
      return;
    }
    setError(null);
    setSelectedFile(file);
  };

  const handleSubmit = async () => {
    if (!selectedFile || submittingRef.current) return;
    const validationErr = validateFile(selectedFile);
    if (validationErr) {
      setError(validationErr);
      return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.uploadInvoice(selectedFile);
      setSelectedFile(null);
      onUploadAccepted(res.run_id);
    } catch (err) {
      // Preserve selectedFile so user can retry on recoverable network/server error
      setError(
        err instanceof Error
          ? err.message
          : 'Could not upload invoice. Check your connection and try again.',
      );
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose();
      }}
    >
      <div
        className="modal-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-dialog-title"
      >
        <div className="modal-header">
          <h2 id="upload-dialog-title" className="modal-title">
            Upload invoice
          </h2>
          <button
            ref={closeBtnRef}
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close upload dialog"
          >
            <X size={18} strokeWidth={1.65} />
          </button>
        </div>

        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 13.5, color: 'var(--color-text-secondary)' }}>
            Upload a single vendor invoice PDF to match against your purchase orders and generate an explainable decision.
          </p>

          <input
            ref={inputRef}
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            aria-label="Choose invoice PDF file"
            onChange={(e) => {
              handleFilePick(e.target.files?.[0] ?? null);
              e.target.value = '';
            }}
          />

          {!selectedFile ? (
            <div
              className={`dropzone ${dragging ? 'dragging' : ''}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                handleFilePick(e.dataTransfer.files?.[0] ?? null);
              }}
            >
              <Upload size={22} strokeWidth={1.65} color="var(--color-text-secondary)" />
              <div style={{ fontSize: 14, fontWeight: 500, color: 'var(--color-text-primary)' }}>
                Drop your PDF invoice here
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--color-text-secondary)' }}>
                PDF format only · Maximum 20 MB
              </div>
              <button
                type="button"
                className="btn-secondary"
                style={{ marginTop: 6 }}
                onClick={() => inputRef.current?.click()}
              >
                Choose file
              </button>
            </div>
          ) : (
            <div className="selected-file-card">
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                <FileText size={20} strokeWidth={1.65} color="var(--color-text-primary)" />
                <div style={{ minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 13.5,
                      fontWeight: 500,
                      color: 'var(--color-text-primary)',
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {selectedFile.name}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--color-text-secondary)' }}>
                    {formatFileSize(selectedFile.size)} · Ready to upload
                  </div>
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                <button
                  type="button"
                  className="btn-secondary"
                  style={{ height: 30, padding: '0 10px', fontSize: 12 }}
                  disabled={submitting}
                  onClick={() => inputRef.current?.click()}
                >
                  Replace
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  disabled={submitting}
                  onClick={() => {
                    setSelectedFile(null);
                    setError(null);
                  }}
                  aria-label="Remove selected file"
                  title="Remove selected file"
                >
                  <Trash2 size={15} strokeWidth={1.65} />
                </button>
              </div>
            </div>
          )}

          {error && (
            <div className="inline-error-banner" role="alert">
              <AlertCircle size={16} strokeWidth={1.85} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>{error}</span>
            </div>
          )}

          {samples.length > 0 && (
            <div style={{ borderTop: '1px solid var(--color-border)', paddingTop: 12 }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 6 }}>
                Synthetic sample invoices (for demo only — do not upload confidential files)
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {samples.map((s) => (
                  <a
                    key={s.file_name}
                    href={api.getSampleDownloadUrl(s.file_name)}
                    download={s.file_name}
                    title={s.description}
                    style={{
                      fontSize: 11.5,
                      color: 'var(--color-text-primary)',
                      background: 'var(--color-surface-subtle)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 6,
                      padding: '3px 8px',
                      textDecoration: 'none',
                    }}
                  >
                    {s.label}
                  </a>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={!selectedFile || submitting}
            onClick={handleSubmit}
          >
            {submitting ? 'Uploading…' : 'Upload & process invoice'}
          </button>
        </div>
      </div>
    </div>
  );
}
