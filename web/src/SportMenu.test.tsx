import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { SportMenu } from "./components/SportMenu";
import { HUB_URL, SPORTS, sportMenu } from "./sports";

describe("sportMenu", () => {
  it("names the button after the current sport", () => {
    expect(sportMenu("mlb").button).toBe("MLB");
    expect(sportMenu("nfl").button).toBe("NFL");
    expect(sportMenu("nope").button).toBe("Sports");
  });

  it("puts the hub first, labelled My Hub", () => {
    expect(sportMenu().hub).toEqual({ label: "Home", detail: "My Hub", url: HUB_URL });
  });

  it("lists every sport in order with exactly the current one marked", () => {
    const m = sportMenu("mlb");
    expect(m.sports.map((s) => s.label)).toEqual(["NBA", "NFL", "MLB"]);
    expect(m.sports.filter((s) => s.current).map((s) => s.key)).toEqual(["mlb"]);
    expect(SPORTS.every((s) => s.url.startsWith("https://keepas3.github.io/"))).toBe(true);
  });
});

describe("SportMenu markup", () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <SportMenu />
    </MemoryRouter>,
  );

  it("starts closed, as a button that says MLB", () => {
    expect(html).toMatch(/<button[^>]*aria-expanded="false"[^>]*>MLB<span/);
    expect(html).toMatch(/<ul[^>]*hidden/);
  });

  it("links the hub, the other sports, and this site's home for the current sport", () => {
    const anchors = html.match(/<a [\s\S]*?<\/a>/g) ?? [];
    expect(anchors).toHaveLength(4);
    expect(html).toContain(`href="${HUB_URL}"`);
    expect(html).toContain("My Hub");
    expect(html).toContain('href="https://keepas3.github.io/NBA-Predictor/"');
    expect(html).toContain('href="https://keepas3.github.io/NFL-Predictor/"');
    // the current sport is an in-app link to "/", with aria-current and the active class (the tick)
    const mlb = anchors.find((tag) => tag.includes(">MLB<"))!;
    expect(mlb).toContain('href="/"');
    expect(mlb).toContain('aria-current="true"');
    expect(mlb).toContain('class="active"');
    expect(html).not.toContain('href="https://keepas3.github.io/MLB-Predictor/"');
    expect(html.match(/aria-current/g)?.length).toBe(1);
  });

  it("has a Sports group heading", () => {
    expect(html).toMatch(/sport-menu-group[^>]*>Sports</);
  });
});
