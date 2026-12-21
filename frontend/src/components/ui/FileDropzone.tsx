import { Upload } from "lucide-react";
import { useRef, useState } from "react";

export function FileDropzone({
  id,
  accept,
  label,
  buttonLabel,
  onFileSelected,
}: {
  id: string;
  accept?: string;
  label: string;
  buttonLabel: string;
  onFileSelected: (file: File) => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) onFileSelected(file);
      }}
      className={`rounded-xl border-2 border-dashed p-5 text-center space-y-2 ${
        dragging ? "border-blue-600 bg-blue-50" : "border-slate-300 bg-slate-50"
      }`}
    >
      <Upload className="w-6 h-6 mx-auto text-slate-500" aria-hidden="true" />
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept={accept}
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) {
            onFileSelected(file);
            e.target.value = "";
          }
        }}
      />
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100"
      >
        {buttonLabel}
      </button>
    </div>
  );
}
