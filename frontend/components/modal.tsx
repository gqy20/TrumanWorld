"use client";

import { createPortal } from "react-dom";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { ScrollArea } from "@/components/scroll-area";
import { useModal } from "@/lib/hooks";

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  children: React.ReactNode;
  variant?: "panel" | "workspace" | "inspector" | "fullscreen";
  showCloseButton?: boolean;
  title?: string;
  subtitle?: string;
  headerActions?: React.ReactNode;
  closeOnEscape?: boolean;
  closeOnBackdrop?: boolean;
}

interface WorkspaceModalShellProps {
  sidebar?: React.ReactNode;
  toolbar?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  sidebarClassName?: string;
  contentClassName?: string;
}

const variantClasses = {
  panel: "max-w-[1152px] min-h-[28rem]",
  workspace: "max-w-[1728px] h-[88vh]",
  inspector: "max-w-[96vw] h-[90vh]",
  fullscreen: "max-w-[96vw] h-[92vh]",
};

export function Modal({
  isOpen,
  onClose,
  children,
  variant = "panel",
  showCloseButton = false,
  title,
  subtitle,
  headerActions,
  closeOnEscape = true,
  closeOnBackdrop = true,
}: ModalProps) {
  const { handleBackdropClick } = useModal({
    isOpen,
    onClose,
    closeOnEscape,
    closeOnBackdrop,
  });
  const reduceMotion = useReducedMotion();

  const modal = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs"
          onClick={handleBackdropClick}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.95 }}
            transition={{ duration: reduceMotion ? 0 : 0.2, ease: "easeOut" }}
            className={`flex max-h-[94vh] w-full ${variantClasses[variant]} flex-col overflow-hidden rounded-3xl border border-white/20 bg-white shadow-2xl`}
            onClick={(e) => e.stopPropagation()}
          >
            {(title || subtitle || showCloseButton || headerActions) && (
              <div className="flex items-center justify-between bg-linear-to-r from-slate-50 to-white px-6 py-4">
                <div className="flex min-w-0 items-baseline gap-3">
                  {title && (
                    <h2 className="truncate text-xl font-semibold text-ink">{title}</h2>
                  )}
                  {subtitle && (
                    <p className="truncate text-sm text-slate-500" title={subtitle}>
                      {subtitle}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  {headerActions}
                  {showCloseButton && (
                    <button
                      type="button"
                      onClick={onClose}
                      className="flex h-8 w-8 items-center justify-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-600"
                    >
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        className="h-5 w-5"
                      >
                        <path d="M18 6L6 18M6 6l12 12" />
                      </svg>
                    </button>
                  )}
                </div>
              </div>
            )}
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );

  if (typeof document === "undefined") {
    return null;
  }

  return createPortal(modal, document.body);
}

export function WorkspaceModalShell({
  sidebar,
  toolbar,
  children,
  footer,
  sidebarClassName = "w-72",
  contentClassName = "px-6 py-5",
}: WorkspaceModalShellProps) {
  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      {sidebar ? (
        <aside className={`flex shrink-0 flex-col border-r border-slate-100 bg-slate-50/50 ${sidebarClassName}`}>
          {sidebar}
        </aside>
      ) : null}
      <div className="min-w-0 flex-1 overflow-hidden bg-white">
        {toolbar ? <div className="bg-slate-50/60 px-6 py-3">{toolbar}</div> : null}
        <ScrollArea className={`h-full overflow-auto ${contentClassName}`}>{children}</ScrollArea>
        {footer ? <div className="bg-white px-6 py-3">{footer}</div> : null}
      </div>
    </div>
  );
}
