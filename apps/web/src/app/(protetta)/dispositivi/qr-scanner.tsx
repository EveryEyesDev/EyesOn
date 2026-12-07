"use client";

// Scanning the computer's QR with the phone camera (ADR-0003).
//
// The browser opens the camera (getUserMedia) only after a tap on "Collega un
// computer" and the user's permission; it turns off as soon as the QR is read
// or the dialog is closed. The images stay on the phone: only the QR text is
// read (jsQR), nothing goes to the server except the code. Before letting the
// computer in, the phone shows who is asking (browser, system, IP) and asks for
// confirmation.
import jsQR from "jsqr";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

const PREFIX = "EYESON-LOGIN1:";

type Info = { device: string; ip: string | null; requested_at: string };
type State =
  | { name: "idle" }
  | { name: "scanning" }
  | { name: "confirm"; code: string; info: Info }
  | { name: "done"; device: string }
  | { name: "error"; message: string };

export default function QrScanner() {
  const router = useRouter();
  const [state, setState] = useState<State>({ name: "idle" });
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }, []);

  // Closing the page turns the camera off.
  useEffect(() => stop, [stop]);

  const found = useCallback(
    async (code: string) => {
      stop();
      const result = await send<Info>("POST", "/api/auth/qr/inspect", { code });
      if (result.ok) setState({ name: "confirm", code, info: result.data });
      else setState({ name: "error", message: result.message });
    },
    [stop],
  );

  // While scanning: one frame at a time, looking for one of the app's QRs.
  useEffect(() => {
    if (state.name !== "scanning") return;
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d", { willReadFrequently: true });
    let frame = 0;
    let stopped = false;
    function tick() {
      if (stopped) return;
      const element = video.current;
      if (element && context && element.readyState === element.HAVE_ENOUGH_DATA) {
        canvas.width = element.videoWidth;
        canvas.height = element.videoHeight;
        context.drawImage(element, 0, 0, canvas.width, canvas.height);
        const image = context.getImageData(0, 0, canvas.width, canvas.height);
        const qr = jsQR(image.data, image.width, image.height, { inversionAttempts: "dontInvert" });
        if (qr?.data.startsWith(PREFIX)) {
          void found(qr.data.slice(PREFIX.length));
          return;
        }
      }
      frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
    };
  }, [state.name, found]);

  async function open() {
    setState({ name: "scanning" });
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      stream.current = media;
      if (video.current) {
        video.current.srcObject = media;
        await video.current.play();
      }
    } catch {
      stop();
      setState({
        name: "error",
        message: "Non riesco ad aprire la fotocamera: consenti l'accesso alla fotocamera per questo sito e riprova.",
      });
    }
  }

  function close() {
    stop();
    setState({ name: "idle" });
  }

  async function approve(code: string, device: string) {
    setBusy(true);
    const result = await send("POST", "/api/auth/qr/approve", { code, remember });
    setBusy(false);
    if (!result.ok) {
      setState({ name: "error", message: result.message });
      return;
    }
    setState({ name: "done", device });
    // The computer gets in on its next poll (within 2 seconds), then shows up
    // in the list.
    setTimeout(() => router.refresh(), 3000);
  }

  if (state.name === "idle" || state.name === "done") {
    return (
      <div className="space-y-3">
        {state.name === "done" && (
          <p className="rounded-lg bg-neutral-50 px-3 py-2 text-sm text-good-ink">
            Fatto: {state.device} è entrato nel gestionale.
          </p>
        )}
        <button type="button" onClick={open} className="primary-button w-full sm:w-auto">
          <Icon name="qr" size={15} />
          Collega un computer
        </button>
      </div>
    );
  }

  if (state.name === "error") {
    return (
      <div className="space-y-3">
        <p className="text-sm text-bad-ink">{state.message}</p>
        <button type="button" onClick={open} className="primary-button w-full sm:w-auto">
          Riprova
        </button>
      </div>
    );
  }

  if (state.name === "confirm") {
    const { code, info } = state;
    return (
      <div className="space-y-4 rounded-2xl border border-neutral-200 bg-white p-4">
        <div>
          <p className="section-kicker">Richiesta di accesso</p>
          <p className="mt-1 text-lg font-semibold">Far entrare {info.device}?</p>
          <p className="text-xs text-neutral-500">
            Richiesta alle {formatDateTime(info.requested_at)}
            {info.ip ? ` da ${info.ip}` : ""}
          </p>
        </div>
        <p className="rounded-lg bg-neutral-50 px-3 py-2 text-xs text-neutral-600">
          Conferma solo se il QR è sullo schermo che hai davanti adesso. Se qualcuno ti ha mandato un QR, annulla.
        </p>
        <label className="flex items-start gap-2 text-sm text-neutral-700">
          <input
            type="checkbox"
            checked={remember}
            onChange={(event) => setRemember(event.target.checked)}
            className="mt-0.5 h-4 w-4 accent-neutral-950"
          />
          <span>
            Ricorda il computer per 30 giorni
            <span className="block text-xs text-neutral-500">Altrimenti resta dentro al massimo 12 ore.</span>
          </span>
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <button type="button" disabled={busy} onClick={() => approve(code, info.device)} className="primary-button">
            Sì, fai entrare
          </button>
          <button type="button" disabled={busy} onClick={close} className="secondary-button">
            Annulla
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="relative mx-auto aspect-square w-full max-w-sm overflow-hidden rounded-2xl bg-neutral-950">
        <video ref={video} playsInline muted className="h-full w-full object-cover" />
        <div className="pointer-events-none absolute inset-10 rounded-xl border-2 border-white/80" aria-hidden="true" />
      </div>
      <p className="text-center text-xs text-neutral-500">Inquadra il QR che vedi sul computer.</p>
      <button type="button" onClick={close} className="secondary-button mx-auto">
        Annulla
      </button>
    </div>
  );
}
