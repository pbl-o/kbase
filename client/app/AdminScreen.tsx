"use client";
// @31 CA11 Read-only Admin screen: four sections of plain text tables.
// Every visible text comes from `texts`; API values are untrusted and always rendered as text.
import { useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  AUDIT_COLUMNS,
  GAP_COLUMNS,
  SKIPPED_COLUMNS,
  TRACE_COLUMNS,
  WIKI_PAGE_COLUMNS,
  loadAdminScreen,
} from "../lib/admin";
import type { AdminScreenModel, Section } from "../lib/admin";
import { COLUMN_TEXTS } from "../lib/adminTexts";
import type { AdminTexts } from "../lib/adminTexts";
import { MeContext } from "./SessionGate";

const TOTAL_KEYS = ["full", "partial", "none", "error"] as const;
const TABLE_CLASS = "w-full border-collapse text-left text-sm";
const HEAD_CLASS = "border-b border-slate-300 p-2 font-medium";
const CELL_CLASS =
  "max-w-md whitespace-pre-wrap break-words border-b border-slate-200 p-2 align-top";

function DataTable({
  columns,
  rows,
  texts,
}: {
  columns: readonly (keyof typeof COLUMN_TEXTS)[];
  rows: string[][];
  texts: AdminTexts;
}) {
  if (rows.length === 0) return <p>{texts.emptyList}</p>;
  return (
    <div className="overflow-x-auto">
      <table className={TABLE_CLASS}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col" className={HEAD_CLASS}>
                {texts[COLUMN_TEXTS[column]]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((cell, cellIndex) => (
                <td key={cellIndex} className={CELL_CLASS}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TotalsTable({
  totals,
}: {
  totals: Record<(typeof TOTAL_KEYS)[number], number>;
}) {
  return (
    <table className={TABLE_CLASS}>
      <thead>
        <tr>
          {TOTAL_KEYS.map((key) => (
            <th key={key} scope="col" className={HEAD_CLASS}>
              {key}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        <tr>
          {TOTAL_KEYS.map((key) => (
            <td key={key} className={CELL_CLASS}>
              {totals[key]}
            </td>
          ))}
        </tr>
      </tbody>
    </table>
  );
}

function InvalidLines({ count, texts }: { count: number; texts: AdminTexts }) {
  if (count === 0) return null;
  return (
    <p className="text-amber-700">
      {texts.invalidLines} {count}
    </p>
  );
}

// The heading stays visible when the section could not be loaded.
function SectionBlock<T>({
  heading,
  section,
  texts,
  children,
}: {
  heading: string;
  section: Section<T>;
  texts: AdminTexts;
  children: (data: T) => ReactNode;
}) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-xl font-bold text-slate-700">{heading}</h2>
      {section.kind === "ok" ? (
        children(section.data)
      ) : (
        <p role="status">{texts.unavailable}</p>
      )}
    </section>
  );
}

function AdminContent({
  model,
  texts,
}: {
  model: AdminScreenModel;
  texts: AdminTexts;
}) {
  if (model.kind === "redirect_login") return null; // navigating away
  if (model.kind === "forbidden") return <p role="status">{texts.forbidden}</p>;
  if (model.kind === "unavailable") {
    return <p role="status">{texts.unavailable}</p>;
  }
  return (
    <>
      <SectionBlock
        heading={texts.tracesHeading}
        section={model.traces}
        texts={texts}
      >
        {(data) => (
          <>
            <InvalidLines count={data.invalidLines} texts={texts} />
            <DataTable columns={TRACE_COLUMNS} rows={data.rows} texts={texts} />
          </>
        )}
      </SectionBlock>
      <SectionBlock
        heading={texts.coverageHeading}
        section={model.coverage}
        texts={texts}
      >
        {(data) => (
          <>
            <InvalidLines count={data.invalidLines} texts={texts} />
            <h3 className="font-bold text-slate-700">{texts.totalsHeading}</h3>
            <TotalsTable totals={data.totals} />
            <h3 className="font-bold text-slate-700">{texts.gapsHeading}</h3>
            <DataTable columns={GAP_COLUMNS} rows={data.rows} texts={texts} />
          </>
        )}
      </SectionBlock>
      <SectionBlock
        heading={texts.wikiHeading}
        section={model.wiki}
        texts={texts}
      >
        {(data) => (
          <>
            <p>{data.indexPresent ? texts.indexPresent : texts.indexMissing}</p>
            <p>
              {texts.pageCount} {data.pageCount}
            </p>
            <DataTable
              columns={WIKI_PAGE_COLUMNS}
              rows={data.pages}
              texts={texts}
            />
            <h3 className="font-bold text-slate-700">{texts.skippedHeading}</h3>
            <DataTable
              columns={SKIPPED_COLUMNS}
              rows={data.skipped}
              texts={texts}
            />
          </>
        )}
      </SectionBlock>
      <SectionBlock
        heading={texts.auditHeading}
        section={model.audit}
        texts={texts}
      >
        {(data) => (
          <DataTable columns={AUDIT_COLUMNS} rows={data.rows} texts={texts} />
        )}
      </SectionBlock>
    </>
  );
}

export default function AdminScreen({ texts }: { texts: AdminTexts }) {
  const me = useContext(MeContext); // @31 CA15 the /v1/me result of SessionGate
  const [model, setModel] = useState<AdminScreenModel | null>(null);

  useEffect(() => {
    if (me.kind === "pending") return; // @31 CA15 runs again when `me` arrives
    let cancelled = false;
    void loadAdminScreen(globalThis.fetch, me).then((next) => {
      if (cancelled) return; // result of an unmounted screen (Strict Mode)
      setModel(next);
      if (next.kind === "redirect_login") window.location.assign("/login");
    });
    return () => {
      cancelled = true;
    };
  }, [me]);

  return (
    <main className="mx-auto mt-10 flex max-w-7xl flex-col gap-10 p-6 text-slate-900">
      <h1 className="text-2xl font-extrabold text-slate-700">{texts.title}</h1>
      {model !== null && <AdminContent model={model} texts={texts} />}
    </main>
  );
}
