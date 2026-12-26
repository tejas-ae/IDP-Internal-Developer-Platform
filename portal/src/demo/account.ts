import { useSyncExternalStore } from "react";

/** The account of the demo. Everybody has the same one, and it opens nothing but the demo in this browser. */
export const guest = { name: "developer", mail: "developer@idp.example" };
const key = "idp.demo.signed-in";
const listeners = new Set<() => void>();
function change(signedIn: boolean) {
  if (signedIn) sessionStorage.setItem(key, "yes");
  else sessionStorage.removeItem(key);
  listeners.forEach((listener) => listener());
}
export const signIn = () => change(true);
export const signOut = () => change(false);
/** Whether somebody came in through the sign-in page. The demo is open without it as well. */
export const useSignedIn = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => sessionStorage.getItem(key) === "yes",
    () => false,
  );
