import { useEffect, useRef, useState } from 'react';
import { Canvas } from '@react-three/fiber';
import { Murmuration } from './components/Murmuration';
import type { HandState } from './components/useHandTracker';

type Detection = {
  gesture: 'open' | 'fist';
  confidence: number;
  box: [number, number, number, number];
};

const gestures = { open: '张掌', fist: '握拳' };
const zero = { x: 0, y: 0, z: 0 };

export default function CourseDemo() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const handsRef = useRef<HandState[]>([]);
  const volumeRef = useRef(0);
  const [running, setRunning] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [detection, setDetection] = useState<Detection | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!running || !videoRef.current) return;

    const video = videoRef.current;
    const frame = document.createElement('canvas');
    frame.width = 480;
    frame.height = 360;
    const context = frame.getContext('2d');
    const controller = new AbortController();
    let stream: MediaStream | undefined;
    let timer: number | undefined;

    async function predict() {
      try {
        if (!context) throw new Error('无法读取摄像头画面');
        context.drawImage(video, 0, 0, frame.width, frame.height);
        const image = await new Promise<Blob | null>(resolve =>
          frame.toBlob(resolve, 'image/jpeg', 0.8),
        );
        if (!image || controller.signal.aborted) return;
        const response = await fetch('/api/detect', {
          method: 'POST',
          headers: { 'Content-Type': 'image/jpeg' },
          body: image,
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
        });
        if (!response.ok) throw new Error('本地检测服务不可用，请检查服务是否已启动');
        const result: Detection | null = await response.json();
        if (controller.signal.aborted) return;

        if (result) {
          const [left, top, right, bottom] = result.box;
          handsRef.current = [{
            x: 1 - (left + right) / 2,
            y: (top + bottom) / 2,
            z: 0,
            gesture: result.gesture,
            direction: zero,
            velocity: zero,
          }];
        } else {
          handsRef.current = [];
        }
        setDetection(result);
        setDetecting(true);
        timer = window.setTimeout(predict, 70);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : '实时检测失败');
        setRunning(false);
      }
    }

    async function startCamera() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 } },
        });
        if (controller.signal.aborted) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        video.srcObject = stream;
        await video.play();
        if (!controller.signal.aborted) void predict();
      } catch {
        if (controller.signal.aborted) return;
        setError('无法打开摄像头，请检查浏览器权限和设备连接');
        setRunning(false);
      }
    }

    void startCamera();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      stream?.getTracks().forEach(track => track.stop());
      video.srcObject = null;
      handsRef.current = [];
      setDetection(null);
      setDetecting(false);
    };
  }, [running]);

  const box = detection?.box;

  return (
    <main className="flex h-dvh min-h-[440px] flex-col overflow-hidden bg-[#3b4759] text-zinc-100">
      <header className="shrink-0 px-5 pt-5 sm:px-7 sm:pt-7">
        <h1 className="text-2xl font-semibold">手势操控鸟群</h1>
        <p className="mt-2 text-sm text-zinc-200">张掌 · 驱散　 握拳 · 形成漩涡</p>
        <button
          className="mt-4 rounded-md bg-white px-4 py-2 text-sm font-medium text-zinc-950"
          onClick={() => { setError(null); setRunning(!running); }}
        >
          {running ? '停止摄像头' : '启动摄像头'}
        </button>
        {error && <p role="alert" className="mt-2 text-sm text-red-200">{error}</p>}
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 p-4 md:flex-row md:gap-4">
        <div className="relative min-h-0 min-w-0 flex-1 self-stretch overflow-hidden rounded-lg">
          <Canvas camera={{ position: [0, 0, 26], fov: 60 }}>
            <color attach="background" args={['#3b4759']} />
            <ambientLight intensity={0.85} />
            <directionalLight position={[10, 10, 5]} intensity={1.2} />
            <Murmuration handsRef={handsRef} volumeRef={volumeRef} keepInFrame />
          </Canvas>
        </div>
        <section className="w-40 shrink-0 self-end overflow-hidden sm:w-52 md:w-[32%] md:max-w-sm md:self-center rounded-lg border border-zinc-600 bg-zinc-950/90">
          <div className="relative aspect-[4/3]">
            <video ref={videoRef} muted playsInline className="h-full w-full -scale-x-100 object-fill" />
            {box && (
              <div
                className="pointer-events-none absolute border-2 border-emerald-400"
                style={{ left: (1 - box[2]) * 100 + '%', top: box[1] * 100 + '%',
                  width: (box[2] - box[0]) * 100 + '%', height: (box[3] - box[1]) * 100 + '%' }}
              />
            )}
          </div>
          <p className="px-3 py-2 text-sm tabular-nums">
            {detection ? `${gestures[detection.gesture]} · ${(detection.confidence * 100).toFixed(0)}%`
              : detecting ? '未检测到指定手势' : running ? '正在启动检测…' : '摄像头已关闭'}
          </p>
        </section>
      </div>
    </main>
  );
}
