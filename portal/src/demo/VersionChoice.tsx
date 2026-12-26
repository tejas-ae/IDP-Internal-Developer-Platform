import type { Broken } from "./world";

const versions: { broken?: Broken; title: string; text: string }[] = [
  {
    title: "It works",
    text: "It goes online, and the old version answers until then.",
  },
  {
    broken: "early",
    title: "It fails its test run",
    text: "GitHub starts it once and notices. Nothing on AWS is touched.",
  },
  {
    broken: "late",
    title: "It fails only in the cluster",
    text: "It gets two minutes to become healthy. Then the last good version comes back.",
  },
];

/** What is in the next commit. In the demo nobody writes code, so the visitor only says how it ends. */
export function VersionChoice({
  value,
  onChange,
}: {
  value?: Broken;
  onChange: (value?: Broken) => void;
}) {
  return (
    <fieldset className="choices">
      <legend>What does the new version do?</legend>
      {versions.map(({ broken, title, text }) => (
        <label key={title}>
          <input
            type="radio"
            name="version"
            checked={value === broken}
            onChange={() => onChange(broken)}
          />
          <span>
            <strong>{title}</strong>
            <small>{text}</small>
          </span>
        </label>
      ))}
    </fieldset>
  );
}
