import { useCallback, useEffect, useRef, useState } from 'react';

interface SpeechRecognitionAlternative {
  transcript: string;
}

interface SpeechRecognitionResult {
  0: SpeechRecognitionAlternative;
  isFinal: boolean;
}

interface SpeechRecognitionEvent {
  results: ArrayLike<SpeechRecognitionResult>;
}

interface BrowserSpeechRecognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: SpeechRecognitionEvent) => void) | null;
  onerror: ((ev: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function useSpeechInput(onTranscript: (text: string) => void) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const recRef = useRef<BrowserSpeechRecognition | null>(null);

  useEffect(() => {
    const w = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    setSupported(Boolean(Ctor));
    return () => {
      recRef.current?.stop();
    };
  }, []);

  const toggleListening = useCallback(() => {
    const w = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      setStatusMessage('当前浏览器暂不支持语音识别，已为你保持文字输入模式。');
      return;
    }

    if (listening && recRef.current) {
      recRef.current.stop();
      setListening(false);
      return;
    }

    const rec = new Ctor();
    rec.lang = 'zh-CN';
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (ev) => {
      const pieces: string[] = [];
      for (let i = 0; i < ev.results.length; i += 1) {
        pieces.push(ev.results[i][0].transcript);
      }
      const combined = pieces.join('');
      if (combined.trim()) {
        onTranscript(combined);
      }
    };
    rec.onerror = () => {
      setListening(false);
      setStatusMessage('语音识别未获取麦克风权限或已取消，可直接改用文字输入。');
    };
    rec.onend = () => {
      setListening(false);
    };

    recRef.current = rec;
    setStatusMessage(null);
    setListening(true);
    rec.start();
  }, [listening, onTranscript]);

  return { supported, listening, statusMessage, toggleListening };
}
