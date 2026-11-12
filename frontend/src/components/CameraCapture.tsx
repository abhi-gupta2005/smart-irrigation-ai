"use client";

// Camera capture with upload fallback. The camera is opened only after the user clicks the
// button (browser permission prompt); if permission is denied or no camera exists, the file
// picker remains available.
import { Camera, ImageUp, RefreshCw, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Notice } from "./ui";

export interface CapturedImage { blob: Blob; name: string; via: "camera" | "upload"; previewUrl: string }

export function CameraCapture({ onCapture, disabled }: { onCapture: (image: CapturedImage) => void; disabled?: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [active, setActive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setActive(false);
  }, []);

  useEffect(() => stop, [stop]);  // release the camera when leaving the page

  const start = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("This browser cannot access a camera here (a secure https:// or localhost page is required). Upload a photo instead.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 } }, audio: false });
      streamRef.current = stream;
      setActive(true);
      requestAnimationFrame(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => undefined);
        }
      });
    } catch (err) {
      const name = (err as DOMException)?.name;
      setError(name === "NotAllowedError"
        ? "Camera permission was denied. Allow camera access in the browser's site settings, or upload a photo instead."
        : name === "NotFoundError" ? "No camera was found on this device. Upload a photo instead."
          : "The camera could not be started. Upload a photo instead.");
    }
  };

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")?.drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      if (!blob) return;
      stop();
      onCapture({ blob, name: `capture-${Date.now()}.jpg`, via: "camera", previewUrl: URL.createObjectURL(blob) });
    }, "image/jpeg", 0.92);
  };

  const onFile = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) { setError("Please choose an image file (JPEG, PNG or WebP)."); return; }
    setError(null);
    onCapture({ blob: file, name: file.name, via: "upload", previewUrl: URL.createObjectURL(file) });
  };

  return (
    <div className="space-y-3">
      {error && <Notice tone="warning">{error}</Notice>}
      {active ? (
        <div className="space-y-3">
          <div className="overflow-hidden rounded-xl bg-black">
            <video ref={videoRef} playsInline muted className="mx-auto max-h-[60vh] w-full object-contain" />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={capture}><Camera className="h-4 w-4" /> Take photo</Button>
            <Button variant="secondary" onClick={stop}><X className="h-4 w-4" /> Close camera</Button>
          </div>
          <p className="hint">Fill the frame with leaves, hold steady and avoid direct glare.</p>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button onClick={start} disabled={disabled}><Camera className="h-4 w-4" /> Open camera</Button>
          <Button variant="secondary" onClick={() => fileRef.current?.click()} disabled={disabled}><ImageUp className="h-4 w-4" /> Upload photo</Button>
          <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={onFile} />
        </div>
      )}
    </div>
  );
}

export function RetakeButton({ onClick }: { onClick: () => void }) {
  return <Button variant="secondary" size="sm" onClick={onClick}><RefreshCw className="h-3.5 w-3.5" /> Choose another photo</Button>;
}
