import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router";
import { sportMenu } from "../sports";

function Entry({ name, detail }: { name: string; detail: string }) {
  return (
    <>
      <span className="sport-menu-name">{name}</span>
      <span className="sport-menu-detail">{detail}</span>
    </>
  );
}

/** The top bar's sport button, e.g. "MLB ▾". It opens the hub ("Home", labelled "My Hub") and a
 * Sports group with every forecaster; this sport carries a tick and links to this site's home.
 * A plain disclosure like the hub page's own menu: Escape or a click elsewhere closes it, and the
 * arrow keys move between the links. */
export function SportMenu() {
  const menu = sportMenu();
  const [open, setOpen] = useState(false);
  const nav = useRef<HTMLElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const focusFirst = useRef(false);
  const listId = useId();
  const links = () => Array.from(list.current?.querySelectorAll("a") ?? []);

  // a click anywhere else closes it
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!nav.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("click", away);
    return () => document.removeEventListener("click", away);
  }, [open]);

  // opening with the arrow key moves focus into the list once it is showing
  useEffect(() => {
    if (open && focusFirst.current) links()[0]?.focus();
    focusFirst.current = false;
  }, [open]);

  const buttonKeys = (e: KeyboardEvent) => {
    if (e.key !== "ArrowDown") return;
    e.preventDefault();
    if (open) links()[0]?.focus();
    else {
      focusFirst.current = true;
      setOpen(true);
    }
  };
  const navKeys = (e: KeyboardEvent) => {
    if (e.key === "Escape" && open) {
      setOpen(false);
      button.current?.focus();
    } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && list.current?.contains(e.target as Node)) {
      e.preventDefault();
      const all = links();
      const i = all.indexOf(document.activeElement as HTMLAnchorElement);
      all[(i + (e.key === "ArrowDown" ? 1 : all.length - 1)) % all.length]?.focus();
    }
  };

  return (
    <nav
      className="sport-menu"
      aria-label="Sports"
      ref={nav}
      onKeyDown={navKeys}
      onBlur={(e) => {
        if (!nav.current?.contains(e.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        type="button"
        className="sport-menu-button"
        ref={button}
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={buttonKeys}
      >
        {menu.button}
        <span className="chev" aria-hidden="true">▾</span>
      </button>
      <ul className="sport-menu-list" id={listId} ref={list} hidden={!open}>
        <li>
          <a href={menu.hub.url}>
            <Entry name={menu.hub.label} detail={menu.hub.detail} />
          </a>
        </li>
        <li className="sport-menu-group" role="presentation">Sports</li>
        {menu.sports.map((s) => (
          <li key={s.key}>
            {s.current ? (
              <Link to="/" className="active" aria-current="true" onClick={() => setOpen(false)}>
                <Entry name={s.label} detail={s.name} />
              </Link>
            ) : (
              <a href={s.url}>
                <Entry name={s.label} detail={s.name} />
              </a>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}
