import {
  ButtonItem,
  DropdownItem,
  Field,
  Navigation,
  PanelSection,
  PanelSectionRow,
  Router,
  SliderField,
  TextField,
  ToggleField,
  staticClasses,
} from "@decky/ui";
import { callable, definePlugin, toaster } from "@decky/api";
import { useCallback, useEffect, useRef, useState } from "react";
import { words } from "./i18n";

interface Status {
  enabled: boolean;
  state: "stopped" | "starting" | "running" | "busy" | "error" | "missing";
  error: string;
  port: number;
  version: string;
}

interface Remote {
  enabled: boolean;
  running: boolean;
  code: string;
  urls: string[];
  link: string | null;
  qr: string | null;
  browsers: number;
}

interface Quick {
  device: { state: string; address: string | null; name: string | null; info: { screenOn?: boolean } | null };
  saved: { address: string | null; name: string | null };
  brightness: number | null;
  weatherPlace: string | null;
  language: string;
  gamer: Record<string, unknown> & { auto: boolean };
  machine: string;
  live: { paused: boolean; pinned: string | null; showing: string | null; label: string; game: string | null };
  playlist: number;
  playlistLive?: number;
  remote: Remote | null;
}

interface Found {
  address: string;
  name: string;
}

const getStatus = callable<[], Status>("status");
const setEnabled = callable<[enabled: boolean], Status>("set_enabled");
const retryCore = callable<[], Status>("retry");
const rawCall = callable<[name: string, args: unknown[]], { result?: unknown; error?: string }>("call");
const fullLink = callable<[], string | null>("full_link");

const TITLE = "🦊 Kitsune Pixel";
const MACHINES = ["deck", "ps5", "laptop", "desktop", "phone"];  // as in the app's "Onde você joga"
const STEAM_EVERY = 15000;  // the core forgets the game if it hears nothing for 45 s

declare const SteamClient: {
  GameSessions?: { RegisterForAppLifetimeNotifications?: (cb: (e: unknown) => void) => { unregister?: () => void } };
};

async function api<T>(name: string, ...args: unknown[]): Promise<T> {
  const answer = await rawCall(name, args);
  if (answer.error !== undefined) throw new Error(answer.error);
  return answer.result as T;
}

function complain(error: unknown) {
  toaster.toast({ title: TITLE, body: error instanceof Error ? error.message : String(error) });
}

function spacedCode(code: string) {
  return code.length === 6 ? `${code.slice(0, 3)} ${code.slice(3)}` : code;
}

function Content() {
  const [status, setStatus] = useState<Status | null>(null);
  const [quick, setQuick] = useState<Quick | null>(null);
  const [qr, setQr] = useState<string | null>(null);
  const [found, setFound] = useState<Found[] | null>(null);
  const [working, setWorking] = useState("");
  const [brightness, setBrightness] = useState<number | null>(null);
  const [city, setCity] = useState("");
  // brightness: the slider shows the value being dragged, sends the newest one as soon as the last send is done, and
  // keeps showing it a moment after, so it never jumps back to the old value while the panel catches up
  const bright = useRef<{ busy: boolean; next: number | null; release?: number }>({ busy: false, next: null });
  const t = words(quick?.language);

  const refresh = useCallback(async () => {
    try {
      const st = await getStatus();
      setStatus(st);
      if (st.state === "running" || st.state === "starting") {
        const answer = await rawCall("quick_state", []);
        if (answer.result) setQuick(answer.result as Quick);
      } else {
        setQuick(null);
      }
    } catch (error) {
      console.error("Kitsune Pixel", error);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 2000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const remoteOn = !!quick?.remote?.enabled;
  useEffect(() => {
    // the QR is drawn once when the remote is on (and again after a new code), not at every refresh
    if (!remoteOn) {
      setQr(null);
      return;
    }
    api<Remote>("remote_info").then((info) => setQr(info.qr)).catch(() => setQr(null));
  }, [remoteOn, quick?.remote?.code]);

  const run = async (label: string, job: () => Promise<unknown>) => {
    if (working) return;
    setWorking(label);
    try {
      await job();
    } catch (error) {
      complain(error);
    } finally {
      setWorking("");
      refresh();
    }
  };

  const scan = () => run("scan", async () => {
    setFound(null);
    const list = await api<Found[]>("scan");
    setFound(list);
    if (!list.length) toaster.toast({ title: TITLE, body: t.noneFound });
  });

  const connect = (address: string, name: string | null) => run("connect", async () => {
    await api("connect", address, name);
    setFound(null);
  });

  const sendBrightness = async () => {
    const state = bright.current;
    if (state.busy || state.next == null) return;
    const value = state.next;
    state.next = null;
    state.busy = true;
    window.clearTimeout(state.release);
    try {
      await api("set_brightness", value);
    } catch (error) {
      complain(error);
    } finally {
      state.busy = false;
    }
    if (state.next != null) return sendBrightness();
    await refresh();
    state.release = window.setTimeout(() => setBrightness(null), 1500);
  };

  const onBrightness = (value: number) => {
    setBrightness(value);
    bright.current.next = value;
    sendBrightness();
  };

  const disconnect = () => run("disconnect", () => api("disconnect"));

  const showLive = (kind: string) => run(kind, () => api("show_live", kind));

  // typed here because Steam's keyboard opens for the quick access menu's own fields, not always in its browser
  const saveCity = () => run("city", async () => {
    await api("set_weather_place", city.trim());
    setCity("");
  });

  const openFull = async () => {
    const url = await fullLink();
    if (!url) return complain(t.failed);
    Navigation.CloseSideMenus();
    Navigation.NavigateToExternalWeb(url);
  };

  if (!status) return <PanelSection><PanelSectionRow><Field label={t.starting} /></PanelSectionRow></PanelSection>;

  const device = quick?.device;
  const connected = device?.state === "connected";
  const connecting = device?.state === "connecting" || working === "connect";
  const live = quick?.live;
  // the core's labels are in Portuguese: name the screen in the panel's own language
  const kind = live?.pinned || live?.showing || "";
  const screens: Record<string, string> = {
    clock: t.clock, foxclock: t.clock, weather: t.weather, gamer: t.gamer, pet: t.pet, scene: t.scene, intro: t.intro, sound: t.sound, monitor: t.monitor, spotify: "Spotify",
  };
  const now = screens[kind] || live?.label || (live?.paused ? "" : t.playlist);
  const machines: Record<string, string> = { deck: "Steam Deck", ps5: "PS5", laptop: t.laptop, desktop: t.desktop, phone: t.phone };
  const saved = quick?.saved;

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ToggleField label={t.active} description={t.activeHelp} checked={status.enabled}
            onChange={async (on) => setStatus(await setEnabled(on))} />
        </PanelSectionRow>
        {status.enabled && status.state === "starting" && !quick && (
          <PanelSectionRow><Field label={t.starting} /></PanelSectionRow>
        )}
        {status.enabled && (status.state === "busy" || status.state === "error" || status.state === "missing") && (
          <>
            <PanelSectionRow>
              <Field label={status.state === "error" ? `${t.failed} (${status.error})` : ""}
                description={status.state === "busy" ? t.busy : status.state === "missing" ? t.missing : ""} />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={async () => setStatus(await retryCore())}>{t.retry}</ButtonItem>
            </PanelSectionRow>
          </>
        )}
      </PanelSection>

      {quick && (
        <PanelSection title={t.display}>
          <PanelSectionRow>
            <Field label={device?.name || saved?.name || "iDotMatrix"}
              description={connected ? t.connected : connecting ? t.connecting : t.disconnected} />
          </PanelSectionRow>
          {connected ? (
            <>
              <PanelSectionRow>
                <ToggleField label={t.screenOn} checked={device?.info?.screenOn !== false}
                  onChange={(on) => run("power", () => api("set_power", on))} />
              </PanelSectionRow>
              <PanelSectionRow>
                {/* the display does not tell its brightness: no number until one is chosen here or in the app */}
                <SliderField label={t.brightness} value={brightness ?? quick.brightness ?? 50} min={5} max={100}
                  step={5} showValue={(brightness ?? quick.brightness) != null} valueSuffix="%"
                  description={(brightness ?? quick.brightness) == null ? t.brightnessUnknown : undefined}
                  onChange={onBrightness} />
              </PanelSectionRow>
              <PanelSectionRow>
                <ButtonItem layout="below" disabled={!!working} description={t.disconnectHelp} onClick={disconnect}>
                  {working === "disconnect" ? "…" : t.disconnect}
                </ButtonItem>
              </PanelSectionRow>
            </>
          ) : (
            <>
              {saved?.address && (
                <PanelSectionRow>
                  <ButtonItem layout="below" disabled={!!working || connecting}
                    onClick={() => connect(saved.address!, saved.name)}>
                    {t.connectTo} {saved.name || saved.address}
                  </ButtonItem>
                </PanelSectionRow>
              )}
              <PanelSectionRow>
                <ButtonItem layout="below" disabled={!!working || connecting} onClick={scan}>
                  {working === "scan" ? t.searching : saved?.address ? t.searchOther : t.search}
                </ButtonItem>
              </PanelSectionRow>
              {found?.map((item) => (
                <PanelSectionRow key={item.address}>
                  <ButtonItem layout="below" label={item.address} disabled={!!working}
                    onClick={() => connect(item.address, item.name)}>
                    {item.name || item.address}
                  </ButtonItem>
                </PanelSectionRow>
              ))}
            </>
          )}
        </PanelSection>
      )}

      {quick && connected && (
        <PanelSection title={t.showNow}>
          <PanelSectionRow>
            <Field label={t.now} description={live?.game ? `${t.game}: ${live.game}` : undefined}>{now}</Field>
          </PanelSectionRow>
          {([["clock", t.clock], ["weather", t.weather], ["gamer", t.gamer], ["pet", t.pet], ["scene", t.scene], ["sound", t.sound], ["monitor", t.monitor], ["spotify", "Spotify"]] as const)
            .filter(([kind]) => kind !== "weather" || quick.weatherPlace)  // the weather needs a place first
            .map(([kind, label]) => (
              <PanelSectionRow key={kind}>
                <ButtonItem layout="below" disabled={!!working} onClick={() => showLive(kind)}>
                  {working === kind ? "…" : label}
                </ButtonItem>
              </PanelSectionRow>
            ))}
          {quick.playlist + (quick.playlistLive || 0) > 0 && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={!!working}
                onClick={() => run("playlist", () => api("sync_playlist"))}>
                {working === "playlist" ? "…" : t.backToPlaylist}
              </ButtonItem>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={!!working} onClick={() => run("intro", () => api("play_intro"))}
              description={`${t.machine}: ${machines[quick.machine] || quick.machine}`}>
              {working === "intro" ? "…" : t.introTest}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <DropdownItem label={t.wherePlay} description={t.wherePlayHelp} disabled={!!working} layout="below"
              rgOptions={["auto", ...MACHINES].map((kind) => ({
                data: kind,
                label: kind === "auto" ? t.automatic : machines[kind],  // the machine it found is named just above
              }))}
              selectedOption={quick.gamer?.device || "auto"}
              onChange={(option) => run("device", () => api("set_gamer", { ...quick.gamer, device: option.data }))} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label={t.gamerAuto} description={t.gamerAutoHelp} checked={!!quick.gamer?.auto}
              onChange={(on) => run("gamerAuto", () => api("set_gamer", { ...quick.gamer, auto: on }))} />
          </PanelSectionRow>
        </PanelSection>
      )}

      {quick && (
        <PanelSection title={t.weather}>
          <PanelSectionRow>
            <Field label={t.place} description={quick.weatherPlace ? undefined : t.placeHelp}>
              {quick.weatherPlace || "–"}
            </Field>
          </PanelSectionRow>
          <PanelSectionRow>
            <TextField label={t.cityField} value={city} onChange={(e) => setCity(e.target.value)} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={!!working || !city.trim()} onClick={saveCity}>
              {working === "city" ? "…" : t.saveCity}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      )}

      {quick && (
        <PanelSection title={t.remote}>
          <PanelSectionRow>
            <ToggleField label={t.remoteOn} description={t.remoteHelp} checked={remoteOn}
              onChange={(on) => run("remote", () => api("set_remote", on))} />
          </PanelSectionRow>
          {remoteOn && quick.remote && (
            <>
              {qr && (
                <PanelSectionRow>
                  <div style={{ display: "flex", justifyContent: "center", padding: "4px 0" }}>
                    <img src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(qr)}`}
                      style={{ width: 168, height: 168, imageRendering: "pixelated", borderRadius: 6 }} />
                  </div>
                </PanelSectionRow>
              )}
              <PanelSectionRow>
                <Field label={`${t.code}: ${spacedCode(quick.remote.code)}`}
                  description={quick.remote.urls.join("  ")} />
              </PanelSectionRow>
              <PanelSectionRow>
                <ButtonItem layout="below" disabled={!!working}
                  onClick={() => run("code", () => api("new_remote_code"))}>{t.newCode}</ButtonItem>
              </PanelSectionRow>
            </>
          )}
          <PanelSectionRow>
            <ButtonItem layout="below" description={t.openFullHelp} onClick={openFull}>{t.openFull}</ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      )}
    </>
  );
}

// the app icon's fox (app/samples.py FOX) in one color, for Decky's plugin list
const FOX = [
  ".O............O.",
  ".OO..........OO.",
  ".OPO........OPO.",
  ".OPPO......OPPO.",
  ".OPPOOOSSOOOPPO.",
  ".OOOOOOSSOOOOOO.",
  ".OOOOOOOOOOOOOO.",
  ".OOYKOOOOOOKYOO.",
  "WOOYKOOOOOOKYOOW",
  "WWOOOOOOOOOOOOWW",
  "WWWWOOOOOOOOWWWW",
  ".WWWWWOOOOWWWWW.",
  "..WWWWWOOWWWWW..",
  "....WWWWWWWW....",
  "......WKKW......",
  ".......WW.......",
];
const FOX_LIGHT: Record<string, number> = { O: 1, S: 0.7, P: 0.35, W: 0.6 };  // the eyes and the nose stay empty

function PixelIcon() {
  const dots = FOX.flatMap((row, y) => [...row].map((ch, x) => FOX_LIGHT[ch]
    ? <rect key={`${x} ${y}`} x={x} y={y} width={1} height={1} opacity={FOX_LIGHT[ch]} /> : null));
  return <svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" shapeRendering="crispEdges">{dots}</svg>;
}

/** Tells the core which game Steam runs, so only a game really opened counts (no guessing from processes). */
function watchSteam(): () => void {
  let told = "";
  const tell = async (again = false) => {
    type App = { appid?: string | number; display_name?: string } | undefined;
    const running = [Router.MainRunningApp, ...(Router.RunningApps || [])] as App[];
    // Spotify opened from Steam counts as an app there, but it is not a game
    const app = running.find((a) => Number(a?.appid) && (a?.display_name || "").trim().toLowerCase() !== "spotify");
    const game = app ? { appid: Number(app.appid), name: app.display_name || "" } : null;
    const now = JSON.stringify(game);
    if (!again && now === told) return;
    try {
      await api("set_steam_game", game);
      told = now;
    } catch {
      told = "";  // the core is off or starting: say it again next time
    }
  };
  // Steam fills MainRunningApp a moment after the game's process starts or stops
  const subscription = SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.(() => {
    setTimeout(() => tell(), 1500);
    setTimeout(() => tell(), 6000);
  });
  const timer = setInterval(() => tell(true), STEAM_EVERY);
  tell(true);
  return () => {
    clearInterval(timer);
    subscription?.unregister?.();
  };
}

export default definePlugin(() => {
  const stopWatching = watchSteam();
  return {
    name: TITLE,
    titleView: <div className={staticClasses.Title}>{TITLE}</div>,
    content: <Content />,
    icon: <PixelIcon />,
    onDismount() {
      stopWatching();
    },
  };
});
