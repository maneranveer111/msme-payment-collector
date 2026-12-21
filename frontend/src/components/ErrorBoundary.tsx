import { Component, type ReactNode } from "react";
import { withTranslation, type WithTranslation } from "react-i18next";

interface Props extends WithTranslation {
  children: ReactNode;
}

interface State {
  hasError: boolean;
}

class ErrorBoundaryInner extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(): void {
    // Intentionally do not log sensitive state or stack traces to console.
  }

  render() {
    const { t } = this.props;
    if (this.state.hasError) {
      return (
        <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
          <div className="max-w-md w-full rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm space-y-4">
            <h1 className="text-xl font-semibold text-slate-900">
              {t("app.somethingWentWrong")}
            </h1>
            <p className="text-sm text-slate-600">{t("app.somethingWentWrongDesc")}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="min-h-11 px-4 py-2 rounded-lg bg-blue-700 text-white text-sm font-medium hover:bg-blue-800"
            >
              {t("app.reload")}
            </button>
          </div>
        </main>
      );
    }
    return this.props.children;
  }
}

export const ErrorBoundary = withTranslation()(ErrorBoundaryInner);
