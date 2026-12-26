/** How the site gets to another of its doors. main.tsx knows a smoother way than loading a new page. */
let way = (address: string) => location.assign(address);
export const visit = (address: string) => way(address);
export function connectDoors(smoother: (address: string) => void) {
  way = smoother;
}
