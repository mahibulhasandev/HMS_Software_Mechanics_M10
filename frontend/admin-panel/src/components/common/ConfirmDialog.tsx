import React, { useEffect, useId, useRef } from 'react';
import { Button } from './Button';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  cancelLabel?: string;
  variant?: 'primary' | 'danger';
  isLoading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * Accessible confirmation modal built on the native <dialog> element.
 * Follows modern-web-guidance:
 * - Opened via showModal() for built-in inertness, top-layer, Esc dismissal, and focus return.
 * - Omits redundant role="dialog" and aria-modal.
 * - Focuses the safe Cancel action by default.
 */
export const ConfirmDialog: React.FC<ConfirmDialogProps> = ({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  variant = 'primary',
  isLoading = false,
  onConfirm,
  onCancel,
}) => {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.returnValue = '';
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
      dialog.returnValue = '';
    }
  }, [open]);

  const handleCancelEvent = (e: React.SyntheticEvent<HTMLDialogElement>) => {
    e.preventDefault();
    if (!isLoading) {
      onCancel();
    }
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDialogElement>) => {
    if (isLoading) return;
    const dialog = dialogRef.current;
    if (!dialog) return;
    const rect = dialog.getBoundingClientRect();
    const clickedOutside =
      e.clientX < rect.left ||
      e.clientX > rect.right ||
      e.clientY < rect.top ||
      e.clientY > rect.bottom;
    if (clickedOutside) {
      onCancel();
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={descId}
      onCancel={handleCancelEvent}
      onPointerDown={handlePointerDown}
      className="m-auto w-[calc(100%-2rem)] max-w-[440px] rounded-[12px] border border-[#eae8f1] bg-white p-6 text-[#202033] shadow-xl open:flex open:flex-col open:gap-4"
    >
      <div className="flex flex-col gap-2">
        <h1 id={titleId} className="text-[16px] font-bold text-[#202033] leading-snug">
          {title}
        </h1>
        <p id={descId} className="text-[12px] text-[#77778b] leading-relaxed">
          {description}
        </p>
      </div>

      <div className="flex items-center justify-end gap-2.5 pt-2">
        <Button
          variant="outline"
          size="md"
          autoFocus
          disabled={isLoading}
          onClick={onCancel}
        >
          {cancelLabel}
        </Button>
        <Button
          variant={variant === 'danger' ? 'danger' : 'primary'}
          size="md"
          disabled={isLoading}
          onClick={onConfirm}
        >
          {isLoading ? 'Processing...' : confirmLabel}
        </Button>
      </div>
    </dialog>
  );
};
