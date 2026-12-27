import { useState } from "react";
import type { ReactNode } from "react";
import type { Service } from "./domain";
import { costs as measured } from "./facts";
import {
  age,
  apiTime,
  inMonth,
  money,
  months,
  pace,
  price,
  runs,
  spent,
} from "./spending";
import type { Paid, Spending } from "./spending";
import { templateTitle } from "./templates";
import type { Template } from "./templates";
import { useNow } from "./useSpending";

/** The part behind the cents only shows that something is counting. Nobody has to hear it. */
export function Money({ dollars }: { dollars: number }) {
  const { cents, rest } = money(dollars);
  return (
    <span className="money">
      {cents}
      <small aria-hidden="true">{rest}</small>
    </span>
  );
}
/** Dollars that grow while somebody looks at them. */
export function Counting({
  spending,
  of,
}: {
  spending: Spending;
  of: (now: number) => number;
}) {
  const now = useNow(spending.items.some(runs));
  return <Money dollars={of(apiTime(spending, now))} />;
}
const rate = ({ monthly }: Paid) =>
  monthly === null
    ? "Its price is not known here"
    : monthly
      ? `${price(monthly)} a month`
      : "Only what you use";
/** What one service has cost, in one line. Nothing as long as nobody has started it. */
export function CostLine({
  spending,
  service,
}: {
  spending: Spending;
  service: string;
}) {
  const item = spending.items.find((one) => one.id === service);
  if (!item) return null;
  if (!item.monthly) return <>{rate(item)}</>;
  return (
    <>
      <Counting spending={spending} of={(now) => spent(item, now)} />{" "}
      {runs(item) ? `so far, ${rate(item)}` : "in all"}
    </>
  );
}

function Row({
  item,
  dollars,
  largest,
  now,
  templates,
  onOpen,
}: {
  item: Paid;
  dollars: number;
  largest: number;
  now: number;
  templates: Template[];
  /** Missing for a service that is not on the loaded page of the list. */
  onOpen?: () => void;
}) {
  const existed = age((item.until ?? now) - item.since);
  return (
    <li className={"cost" + (runs(item) ? "" : " over")}>
      <span className="cost-of">
        {onOpen ? (
          <button className="link" onClick={onOpen}>
            {item.name}
          </button>
        ) : (
          <strong>{item.name}</strong>
        )}
        <small>
          {templateTitle(item.template, templates)},{" "}
          {runs(item) ? `for ${existed}` : `deleted after ${existed}`}
        </small>
      </span>
      <span className="cost-share" aria-hidden="true">
        <i style={{ width: `${largest ? (100 * dollars) / largest : 0}%` }} />
      </span>
      <span className="cost-money">
        {item.monthly ? <Money dollars={dollars} /> : <span>–</span>}
        <small>{rate(item)}</small>
      </span>
    </li>
  );
}

export function SpendingPage({
  spending,
  missing,
  templates,
  services,
  onOpen,
}: {
  spending: Spending | null;
  /** What to say as long as there are no numbers. */
  missing: string;
  templates: Template[];
  services: Service[];
  onOpen: (service: Service) => void;
}) {
  const tick = useNow(!!spending?.items.some(runs));
  const [chosen, setChosen] = useState<number | null>(null);
  if (!spending)
    return (
      <section className="panel" aria-label="What each service costs">
        <p className="empty">{missing}</p>
      </section>
    );
  const now = apiTime(spending, tick);
  const choices = months(spending.items, now);
  const month = choices.find((one) => one.from === chosen) ?? choices[0];
  const current = month === choices[0];
  const found = inMonth(spending.items, month, now);
  const together = (rows: typeof found) =>
    rows.reduce((sum, { dollars }) => sum + dollars, 0);
  const [on, over] = [true, false].map((running) =>
    found.filter(({ item }) => runs(item) === running),
  );
  const running = spending.items.filter(runs);
  const monthly = pace(running);
  const numbers: [ReactNode, string, string][] = [
    [
      <Money dollars={together(found)} />,
      current ? "This month" : `In ${month.name}`,
      `${found.length} ${found.length === 1 ? "service" : "services"} since the first of the month`,
    ],
    [
      <Money dollars={monthly / 730} />,
      "An hour",
      `${running.length} ${running.length === 1 ? "service is" : "services are"} running now`,
    ],
    [price(monthly), "A month", "If everything stays as it is"],
  ];
  if (!current) numbers[0][2] = "Only what existed then";
  const list = (rows: typeof found) => (
    <ul className="costs">
      {rows.map(({ item, dollars }) => {
        const service = services.find((s) => s.id === item.id);
        return (
          <Row
            key={item.id}
            item={item}
            dollars={dollars}
            largest={found[0].dollars}
            now={now}
            templates={templates}
            onOpen={service && (() => onOpen(service))}
          />
        );
      })}
    </ul>
  );
  return (
    <section className="panel spending" aria-label="What each service costs">
      <div className="numbers">
        {numbers.map(([value, label, note]) => (
          <div key={note}>
            <strong>{value}</strong>
            <span>{label}</span>
            <small>{note}</small>
          </div>
        ))}
      </div>
      <div className="panel-head">
        <div>
          <h2>{current ? "Running now" : month.name}</h2>
        </div>
        {choices.length > 1 && (
          <select
            aria-label="Month"
            value={month.from}
            onChange={(e) => setChosen(Number(e.target.value))}
          >
            {choices.map((one) => (
              <option key={one.from} value={one.from}>
                {one.name}
              </option>
            ))}
          </select>
        )}
      </div>
      {list(current ? on : found)}
      {!(current ? on : found).length && (
        <p className="empty">
          {current
            ? "No service is running, so only the platform itself costs something."
            : "No service existed in this month."}
        </p>
      )}
      <ul className="costs">
        <li className="cost platform">
          <span className="cost-of">
            <strong>The platform itself</strong>
            <small>
              The cluster, its machine and the network, also without any service
            </small>
          </span>
          <span className="cost-money">
            <span>${measured.platformPerDay}</span>
            <small>a day</small>
          </span>
        </li>
      </ul>
      {current && over.length > 0 && (
        <details className="fold">
          <summary>
            {over.length} deleted {over.length === 1 ? "service" : "services"},{" "}
            {money(together(over)).cents} this month
          </summary>
          {list(over)}
        </details>
      )}
      <p className="panel-foot">
        An estimate: the list prices of AWS and the time that a service exists.
        Traffic, stored files and messages come on top, and AWS rounds a load
        balancer up to full hours. The bill itself comes from AWS, about a day
        later.
      </p>
    </section>
  );
}
