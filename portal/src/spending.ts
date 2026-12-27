/**
 * What a service costs while it exists: the monthly price of its template with its settings, and the time.
 *
 * AWS says what something has cost about a day later. This is an estimate for right now. What is paid by use,
 * like traffic or stored files, is not part of it.
 */
export type Paid = {
  id: string;
  name: string;
  team: string;
  template: string;
  /** Dollars a month. Zero if only use costs something, null if this version does not know the price. */
  monthly: number | null;
  /** Milliseconds. From the start of the work on AWS until the removal was proven. */
  since: number;
  until: number | null;
};
export type Spending = {
  items: Paid[];
  /** What the clock of the API said, and what the clock of this browser said when the answer came. */
  asOf: number;
  seen: number;
};

/** A month has this many hours on the price lists of AWS. */
const HOUR = 3_600_000;
const MONTH = 730 * HOUR;

const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
export function normalizeSpending(value: unknown, seen: number): Spending {
  const x = value as { as_of?: unknown; items?: unknown } | null;
  const moment = (time: unknown) =>
    typeof time === "string" ? Date.parse(time) : NaN;
  const asOf = moment(x?.as_of);
  if (!Number.isFinite(asOf) || !Array.isArray(x?.items))
    throw Error("Unsupported list of costs");
  const items = x.items.map((row): Paid => {
    const since = moment(row?.since);
    const until = row?.until === null ? null : moment(row?.until);
    if (
      !uuid.test(row?.service_id) ||
      ![row.name, row.team, row.template].every(
        (text) => typeof text === "string" && text,
      ) ||
      !Number.isFinite(since) ||
      (until !== null && !(until >= since)) ||
      (row.monthly !== null &&
        !(Number.isFinite(row.monthly) && row.monthly >= 0))
    )
      throw Error("Unsupported list of costs");
    const { service_id: id, name, team, template, monthly } = row;
    return { id, name, team, template, monthly, since, until };
  });
  return { items, asOf, seen };
}
/** The time of the API at this moment. The clock of a laptop can be wrong, and it would show in the numbers. */
export const apiTime = ({ asOf, seen }: Spending, now = Date.now()) =>
  asOf + Math.max(0, now - seen);

/** Dollars from the start of this service until now, or only those between two moments. */
export function spent(item: Paid, now: number, from = 0, to = Infinity) {
  const begin = Math.max(item.since, from);
  const end = Math.min(item.until ?? now, now, to);
  return ((item.monthly ?? 0) * Math.max(0, end - begin)) / MONTH;
}
export const runs = (item: Paid) => item.until === null;
/** Dollars a month, if everything stays as it is. */
export const pace = (items: Paid[]) =>
  items.filter(runs).reduce((sum, item) => sum + (item.monthly ?? 0), 0);

export type Month = { from: number; to: number; name: string };
const monthAt = (year: number, month: number): Month => ({
  from: Date.UTC(year, month),
  to: Date.UTC(year, month + 1),
  name: new Date(Date.UTC(year, month)).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }),
});
/** This month and every one before it, back to the first service. AWS counts them in UTC, and so does this. */
export function months(items: Paid[], now: number): Month[] {
  const first = Math.min(now, ...items.map((item) => item.since));
  const today = new Date(now);
  const found: Month[] = [];
  for (
    let year = today.getUTCFullYear(), month = today.getUTCMonth();
    ;
    month--
  ) {
    const one = monthAt(year, month);
    found.push(one);
    if (one.from <= first) return found;
  }
}
/** What existed in this month and what it cost then. What costs most comes first. */
export const inMonth = (items: Paid[], { from, to }: Month, now: number) =>
  items
    .filter(
      (item) => item.since < Math.min(to, now) && (item.until ?? now) > from,
    )
    .map((item) => ({ item, dollars: spent(item, now, from, to) }))
    .sort(
      (a, b) => b.dollars - a.dollars || a.item.name.localeCompare(b.item.name),
    );

/** A price as people write it: cents only where there are some. */
export const price = (dollars: number) =>
  `$${Number.isInteger(dollars) ? dollars : dollars.toFixed(2)}`;
/** Whole cents, and the part of one that is still growing. */
export function money(dollars: number) {
  const [whole, digits] = dollars.toFixed(4).split(".");
  return {
    cents: `$${Number(whole).toLocaleString("en-US")}.${digits.slice(0, 2)}`,
    rest: digits.slice(2),
  };
}
/** How long something has existed, in the two largest units that say something. */
export function age(milliseconds: number) {
  const minutes = Math.max(0, Math.floor(milliseconds / 60_000));
  const [d, h, m] = [
    Math.floor(minutes / 1440),
    Math.floor(minutes / 60) % 24,
    minutes % 60,
  ];
  if (d) return h ? `${d} d ${h} h` : `${d} d`;
  if (h) return m ? `${h} h ${m} min` : `${h} h`;
  return m ? `${m} min` : "less than a minute";
}
