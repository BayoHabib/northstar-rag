"use client";

import Link from "next/link";
import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { RuntimePanel } from "@/components/RuntimePanel";
import { ApiError, fetchBackendStatus, ingestDocument } from "@/lib/api";
import {
  createSessionId,
  readClientRuntimeSettings,
  saveClientRuntimeSettings,
  type ClientRuntimeSettings,
} from "@/lib/runtime";

type IngestionState = "idle" | "submitting" | "success" | "error";

const SAMPLE_METADATA = `{
  "project_id": "northstar-support",
  "document_type": "policy",
  "audience": "support"
}`;

const SUPPORTED_TEXT_EXTENSIONS = [
  ".txt",
  ".md",
  ".markdown",
  ".csv",
  ".json",
  ".html",
  ".htm",
  ".xml",
  ".log",
  ".yaml",
  ".yml",
];

const SUPPORTED_FILE_ACCEPT =
  ".txt,.md,.markdown,.csv,.json,.html,.htm,.xml,.log,.yaml,.yml,text/plain,text/markdown,text/csv,application/json,text/html,application/xml,text/xml";

function getFileExtension(fileName: string): string {
  const match = fileName.toLowerCase().match(/\.[^.]+$/);
  return match?.[0] || "";
}

function inferDocumentType(fileName: string): string {
  const extension = getFileExtension(fileName);

  if (extension === ".md" || extension === ".markdown") return "markdown";
  if (extension === ".csv") return "csv";
  if (extension === ".json") return "json";
  if (extension === ".html" || extension === ".htm") return "html";
  if (extension === ".xml") return "xml";
  if (extension === ".yaml" || extension === ".yml") return "yaml";
  if (extension === ".log") return "log";

  return "text";
}

function stripHtmlMarkup(html: string): string {
  if (typeof window !== "undefined" && typeof window.DOMParser !== "undefined") {
    const doc = new window.DOMParser().parseFromString(html, "text/html");
    return (doc.body.textContent || doc.body.innerText || "").replace(/\s+\n/g, "\n").trim();
  }

  return html
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function normalizeUploadedContent(file: File, rawContent: string): { content: string; metadata: Record<string, unknown> } {
  const documentType = inferDocumentType(file.name);
  let content = rawContent;

  if (documentType === "html") {
    content = stripHtmlMarkup(rawContent);
  } else if (documentType === "json") {
    try {
      content = JSON.stringify(JSON.parse(rawContent), null, 2);
    } catch {
      // Keep raw text if the JSON cannot be parsed.
    }
  }

  return {
    content,
    metadata: {
      original_name: file.name,
      mime_type: file.type || "unknown",
      document_type: documentType,
      file_size_bytes: file.size,
    },
  };
}

function buildSourceUri(file: File): string {
  return `file://${file.name}`;
}

export default function IngestionPage() {
  const [sourceUri, setSourceUri] = useState("file://support-policy.md");
  const [content, setContent] = useState(
    "Returns are accepted within 30 days of purchase when items are in original condition."
  );
  const [metadataText, setMetadataText] = useState(SAMPLE_METADATA);
  const [selectedFileName, setSelectedFileName] = useState<string | null>(null);
  const [state, setState] = useState<IngestionState>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [result, setResult] = useState<{
    documentId: string;
    chunkCount: number;
    sourceUri: string;
  } | null>(null);
  const [runtimeSettings, setRuntimeSettings] = useState<ClientRuntimeSettings>(() =>
    readClientRuntimeSettings()
  );
  const [backendStatus, setBackendStatus] = useState<{
    ready?: Awaited<ReturnType<typeof fetchBackendStatus>>["ready"];
    version?: Awaited<ReturnType<typeof fetchBackendStatus>>["version"];
    error?: string;
  }>({});

  useEffect(() => {
    const storedSettings = readClientRuntimeSettings();
    const nextSessionId = storedSettings.sessionId.trim() || createSessionId();

    setRuntimeSettings({
      ...storedSettings,
      sessionId: nextSessionId,
    });
    saveClientRuntimeSettings({ sessionId: nextSessionId });

    void (async () => {
      try {
        const snapshot = await fetchBackendStatus();
        setBackendStatus({
          ready: snapshot.ready,
          version: snapshot.version,
          error: snapshot.error,
        });
      } catch (error) {
        setBackendStatus({
          error: error instanceof Error ? error.message : "Unable to load backend status.",
        });
      }
    })();
  }, []);

  const persistRuntime = (partial: Partial<ClientRuntimeSettings>) => {
    const next = saveClientRuntimeSettings(partial);
    setRuntimeSettings(next);
  };

  const refreshBackendStatus = async () => {
    try {
      const snapshot = await fetchBackendStatus();
      setBackendStatus({
        ready: snapshot.ready,
        version: snapshot.version,
        error: snapshot.error,
      });
    } catch (error) {
      setBackendStatus({
        error: error instanceof Error ? error.message : "Unable to load backend status.",
      });
    }
  };

  const importFile = async (file: File) => {
    const extension = getFileExtension(file.name);
    if (extension && !SUPPORTED_TEXT_EXTENSIONS.includes(extension)) {
      setState("error");
      setErrorMessage(
        `Unsupported file type "${extension}". Supported formats: ${SUPPORTED_TEXT_EXTENSIONS.join(", ")}.`
      );
      return;
    }

    try {
      const rawContent = await file.text();
      const normalized = normalizeUploadedContent(file, rawContent);

      setSourceUri(buildSourceUri(file));
      setContent(normalized.content);
      setMetadataText(JSON.stringify(normalized.metadata, null, 2));
      setSelectedFileName(file.name);
      setResult(null);
      setState("idle");
      setErrorMessage(null);
    } catch (error) {
      setState("error");
      setErrorMessage(error instanceof Error ? error.message : "Failed to read the selected file.");
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    let metadata: Record<string, unknown> = {};

    try {
      metadata = metadataText.trim() ? (JSON.parse(metadataText) as Record<string, unknown>) : {};
    } catch {
      setState("error");
      setErrorMessage("Metadata must be valid JSON.");
      return;
    }

    setState("submitting");
    setErrorMessage(null);

    try {
      const response = await ingestDocument({
        content,
        source_uri: sourceUri,
        metadata,
        tenantId: runtimeSettings.tenantId || undefined,
        projectId: runtimeSettings.projectId || undefined,
      });

      setResult({
        documentId: response.document_id,
        chunkCount: response.chunk_count,
        sourceUri: response.source_uri,
      });
      setState("success");
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Unknown ingestion error";
      setErrorMessage(message);
      setState("error");
    }
  };

  const loadSample = () => {
    setSourceUri("file://northstar-return-policy.md");
    setContent(
      "Northstar Outfitters accepts returns within 30 days of delivery if items are unused and in original packaging."
    );
    setMetadataText(
      JSON.stringify(
        {
          project_id: "northstar-support",
          document_type: "policy",
          audience: "support",
          region: "us",
        },
        null,
        2
      )
    );
    persistRuntime({ projectId: "northstar-support" });
    setState("idle");
    setErrorMessage(null);
    setResult(null);
    setSelectedFileName(null);
  };

  return (
    <main className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(44,90,160,0.12),_transparent_28%),linear-gradient(180deg,_#f6f7f4_0%,_#eef2f7_100%)] px-4 py-8 sm:px-6 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          className="rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-lg)] sm:p-8"
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-3">
              <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
                Admin Ingestion
              </p>
              <div className="space-y-2">
                <h1 className="text-h1 text-[color:var(--color-text)]">Ingest a document</h1>
                <p className="max-w-3xl text-body text-[color:var(--color-text-secondary)]">
                  Send raw text to the backend, store the document, chunk it, embed it, and write
                  it into the active retrieval backend.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={loadSample}
                className="rounded-full border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-4 py-3 text-body-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
              >
                Load sample
              </button>
              <Link
                href="/"
                className="rounded-full bg-[color:var(--color-brand)] px-4 py-3 text-body-strong text-white transition hover:bg-[color:var(--color-brand-strong)]"
              >
                Back to Ask
              </Link>
            </div>
          </div>
        </motion.section>

        <div className="grid gap-6 lg:grid-cols-[1.3fr_0.7fr]">
          <motion.form
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.05 }}
            onSubmit={handleSubmit}
            className="space-y-5 rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)] sm:p-8"
          >
            <div className="rounded-[24px] border border-dashed border-[color:var(--color-border)] bg-[color:var(--color-bg)] p-4">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                <div className="space-y-1">
                  <p className="text-body-strong text-[color:var(--color-text)]">
                    Import a text-based document
                  </p>
                  <p className="text-caption text-[color:var(--color-text-secondary)]">
                    Upload Markdown, CSV, JSON, HTML, XML, YAML, or plain text. The UI converts
                    the file into backend-ready raw text.
                  </p>
                </div>

                <label className="inline-flex cursor-pointer items-center justify-center rounded-full bg-[color:var(--color-brand)] px-4 py-3 text-body-strong text-white transition hover:bg-[color:var(--color-brand-strong)]">
                  <span>Choose file</span>
                  <input
                    data-testid="ingest-file-input"
                    type="file"
                    accept={SUPPORTED_FILE_ACCEPT}
                    className="hidden"
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      if (!file) {
                        return;
                      }

                      void importFile(file);
                      event.target.value = "";
                    }}
                  />
                </label>
              </div>

              <div className="mt-4 flex flex-wrap gap-2">
                {SUPPORTED_TEXT_EXTENSIONS.map((extension) => (
                  <span
                    key={extension}
                    className="rounded-full border border-[color:var(--color-border-light)] bg-white px-3 py-1 text-caption-strong text-[color:var(--color-text-secondary)]"
                  >
                    {extension}
                  </span>
                ))}
              </div>

              {selectedFileName ? (
                <p className="mt-3 text-caption text-[color:var(--color-text-secondary)]">
                  Imported file: <span className="font-semibold">{selectedFileName}</span>
                </p>
              ) : null}
            </div>

            <label className="block space-y-2">
              <span className="text-body-strong text-[color:var(--color-text)]">Source URI</span>
              <input
                data-testid="ingest-source-uri"
                value={sourceUri}
                onChange={(event) => setSourceUri(event.target.value)}
                placeholder="file://support-policy.md"
                className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
              />
            </label>

            <label className="block space-y-2">
              <span className="text-body-strong text-[color:var(--color-text)]">Content</span>
              <textarea
                data-testid="ingest-content"
                value={content}
                onChange={(event) => setContent(event.target.value)}
                rows={10}
                className="w-full resize-y rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
              />
            </label>

            <label className="block space-y-2">
              <span className="text-body-strong text-[color:var(--color-text)]">Metadata JSON</span>
              <textarea
                data-testid="ingest-metadata"
                value={metadataText}
                onChange={(event) => setMetadataText(event.target.value)}
                rows={8}
                className="w-full resize-y rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 font-mono text-sm text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
              />
            </label>

            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-caption text-[color:var(--color-text-secondary)]">
                The backend will reject invalid metadata and duplicate `source_uri` values.
              </p>

              <button
                data-testid="ingest-submit"
                type="submit"
                disabled={state === "submitting"}
                className="rounded-full bg-[color:var(--color-brand)] px-5 py-3 text-body-strong text-white shadow-[var(--shadow-sm)] transition hover:bg-[color:var(--color-brand-strong)] disabled:cursor-not-allowed disabled:bg-[color:var(--color-muted)]"
              >
                {state === "submitting" ? "Ingesting..." : "Ingest document"}
              </button>
            </div>

            {state === "error" && errorMessage ? (
              <div
                data-testid="ingest-error"
                className="rounded-[20px] border border-[color:var(--color-error-light)] bg-[color:var(--color-error-light)] px-4 py-4 text-body text-[color:var(--color-error)]"
              >
                {errorMessage}
              </div>
            ) : null}

            {state === "success" && result ? (
              <div
                data-testid="ingest-success"
                className="rounded-[20px] border border-[color:var(--color-success-light)] bg-[color:var(--color-success-light)] px-4 py-4 text-body text-[color:var(--color-success)]"
              >
                Ingested <span className="font-semibold">{result.sourceUri}</span> as{" "}
                <span className="font-semibold">{result.documentId}</span> with{" "}
                <span className="font-semibold">{result.chunkCount}</span> chunk(s).
              </div>
            ) : null}
          </motion.form>

          <div className="space-y-6">
            <RuntimePanel
              apiBase={runtimeSettings.apiBase}
              tenantId={runtimeSettings.tenantId}
              apiKey={runtimeSettings.apiKey}
              projectId={runtimeSettings.projectId}
              sessionId={runtimeSettings.sessionId}
              onApiBaseChange={(value) => persistRuntime({ apiBase: value })}
              onTenantIdChange={(value) => persistRuntime({ tenantId: value })}
              onApiKeyChange={(value) => persistRuntime({ apiKey: value })}
              onProjectIdChange={(value) => persistRuntime({ projectId: value })}
              onRotateSession={() => persistRuntime({ sessionId: createSessionId() })}
              ready={backendStatus.ready}
              version={backendStatus.version}
              error={backendStatus.error}
              onRefresh={refreshBackendStatus}
            />

            <motion.aside
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.1 }}
              className="space-y-4 rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)] sm:p-8"
            >
              <div className="space-y-2">
                <h2 className="text-h3 text-[color:var(--color-text)]">What happens</h2>
                <p className="text-body text-[color:var(--color-text-secondary)]">
                  The API stores the raw document, indexes it in the active retrieval backend, and
                  emits an ingestion event for observability.
                </p>
              </div>

              <div className="space-y-3">
                <div className="rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
                  <p className="text-body-strong text-[color:var(--color-text)]">Backend route</p>
                  <p className="mt-1 font-mono text-sm text-[color:var(--color-text-secondary)]">
                    POST /ingestion/documents
                  </p>
                </div>
                <div className="rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
                  <p className="text-body-strong text-[color:var(--color-text)]">Required fields</p>
                  <p className="mt-1 text-body text-[color:var(--color-text-secondary)]">
                    `content`, `source_uri`, optional `metadata`, optional `x-project-id`.
                  </p>
                </div>
                <div className="rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
                  <p className="text-body-strong text-[color:var(--color-text)]">Supported uploads</p>
                  <p className="mt-1 text-body text-[color:var(--color-text-secondary)]">
                    `.txt`, `.md`, `.csv`, `.json`, `.html`, `.xml`, `.yaml`, `.log`
                  </p>
                  <p className="mt-2 text-caption text-[color:var(--color-text-secondary)]">
                    Binary files like PDF or DOCX still need a text extractor before ingestion.
                  </p>
                </div>
                <div className="rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
                  <p className="text-body-strong text-[color:var(--color-text)]">Security</p>
                  <p className="mt-1 text-body text-[color:var(--color-text-secondary)]">
                    Uses the same `x-api-key` and `x-tenant-id` headers as the Q&A flow.
                  </p>
                </div>
              </div>
            </motion.aside>
          </div>
        </div>
      </div>
    </main>
  );
}
