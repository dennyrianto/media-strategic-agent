
import React, { useState, useEffect, useRef, useMemo } from 'react';
import { Sidebar } from './components/Sidebar';
import { StepRenderer } from './components/StepViews';
import { PdfToMarkdownTool } from './components/PdfToMarkdownTool';
import { AppStep, StrategyState, MediaBrief, StepResult } from './types';
import { 
  loadSavedSession, 
  saveSession, 
  clearSavedSession, 
  defaultBrief 
} from './services/storageService';
import { CheckCircle2, BookmarkCheck, X, RotateCcw } from 'lucide-react';

const App: React.FC = () => {
  // Load saved session synchronously once on startup
  const initialSavedSession = useMemo(() => loadSavedSession(), []);

  const [state, setState] = useState<StrategyState>(() => {
    if (initialSavedSession) {
      return {
        currentStep: initialSavedSession.currentStep || AppStep.BriefIngestion,
        brief: initialSavedSession.brief || { ...defaultBrief },
        results: initialSavedSession.results || {},
        isGenerating: false
      };
    }
    return {
      currentStep: AppStep.BriefIngestion,
      brief: { ...defaultBrief },
      results: {},
      isGenerating: false
    };
  });

  const [maxStepReached, setMaxStepReached] = useState<number>(() => {
    if (initialSavedSession?.maxStepReached) {
      return Math.max(1, Math.min(6, initialSavedSession.maxStepReached));
    }
    return 1;
  });

  const [lastSavedAt, setLastSavedAt] = useState<number | null>(() => {
    return initialSavedSession?.lastSavedAt || null;
  });

  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved'>(() => {
    return initialSavedSession ? 'saved' : 'idle';
  });

  const [showRestoredBanner, setShowRestoredBanner] = useState<boolean>(() => {
    // Show notification banner only if actual meaningful progress was restored
    if (!initialSavedSession) return false;
    const hasContent = Boolean(
      initialSavedSession.brief?.brandName?.trim() ||
      initialSavedSession.brief?.summary?.trim() ||
      Object.keys(initialSavedSession.results || {}).length > 0 ||
      initialSavedSession.currentStep > 1
    );
    return hasContent;
  });

  // Standalone tools page (PDF to Markdown). Not part of the 6 steps or the saved session.
  const [showTools, setShowTools] = useState(false);

  const isInitialMount = useRef(true);

  // Auto-save debounced whenever state or progress updates
  useEffect(() => {
    // Avoid re-saving immediately upon initial mount
    if (isInitialMount.current) {
      isInitialMount.current = false;
      return;
    }

    setSaveStatus('saving');
    const timer = setTimeout(() => {
      const res = saveSession({
        currentStep: state.currentStep,
        maxStepReached,
        brief: state.brief,
        results: state.results,
      });
      setLastSavedAt(res.lastSavedAt);
      setSaveStatus('saved');
    }, 350);

    return () => clearTimeout(timer);
  }, [state.currentStep, state.brief, state.results, maxStepReached]);

  // Ensure synchronous save before tab closes or page reloads
  useEffect(() => {
    const handleBeforeUnload = () => {
      saveSession({
        currentStep: state.currentStep,
        maxStepReached,
        brief: state.brief,
        results: state.results,
      });
    };

    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [state.currentStep, state.brief, state.results, maxStepReached]);

  const updateBrief = (newBrief: MediaBrief) => {
    setState(prev => ({ ...prev, brief: newBrief }));
  };

  const updateResult = (step: AppStep, result: StepResult) => {
    setState(prev => ({
      ...prev,
      results: {
        ...prev.results,
        [step]: result
      }
    }));
  };

  const setStep = (step: AppStep) => {
    setState(prev => ({ ...prev, currentStep: step }));
  };

  const handleNextStep = () => {
    const nextStep = state.currentStep + 1;
    // Stop progression after Media Strategy (Step 6)
    if (nextStep <= AppStep.MediaStrategy) {
      setMaxStepReached(prev => Math.max(prev, nextStep));
      setStep(nextStep as AppStep);
    }
  };

  const handleResetSession = () => {
    clearSavedSession();
    setState({
      currentStep: AppStep.BriefIngestion,
      brief: { ...defaultBrief },
      results: {},
      isGenerating: false,
    });
    setMaxStepReached(1);
    setLastSavedAt(null);
    setSaveStatus('idle');
    setShowRestoredBanner(false);
  };

  const hasSavedData = Boolean(
    state.brief.brandName?.trim() ||
    state.brief.summary?.trim() ||
    Object.keys(state.results).length > 0 ||
    maxStepReached > 1
  );

  return (
    <div className="flex h-screen bg-slate-50 text-slate-900 overflow-hidden font-inter selection:bg-indigo-100 selection:text-indigo-900">
      <Sidebar 
        currentStep={state.currentStep} 
        setStep={(step) => { setShowTools(false); setStep(step); }} 
        onOpenTools={() => setShowTools(true)}
        toolsActive={showTools}
        maxStepReached={maxStepReached}
        lastSavedAt={lastSavedAt}
        saveStatus={saveStatus}
        hasSavedData={hasSavedData}
        onResetSession={handleResetSession}
      />
      
      <main className="flex-1 flex flex-col h-full overflow-hidden relative">
        {/* Soft background wash */}
        <div className="absolute inset-0 pointer-events-none z-0">
           <div className="absolute top-[-20%] right-[-10%] w-[560px] h-[560px] bg-indigo-300/15 rounded-full blur-[120px]"></div>
           <div className="absolute bottom-[-20%] left-[-10%] w-[480px] h-[480px] bg-indigo-200/20 rounded-full blur-[120px]"></div>
        </div>

        {/* Restored Session Notification Banner */}
        {showRestoredBanner && (
          <div className="z-20 bg-indigo-50/80 backdrop-blur border-b border-indigo-100 px-8 py-2.5 flex items-center justify-between text-xs text-blue-950 transition-all shadow-xs">
            <div className="flex items-center gap-2.5">
              <span className="p-1 rounded bg-blue-100/80 text-blue-700">
                <BookmarkCheck size={14} />
              </span>
              <span>
                <strong>Session restored:</strong> Resumed progress for{' '}
                <span className="font-semibold text-blue-800">
                  {state.brief.brandName?.trim() || 'your active brief'}
                </span>{' '}
                at Step {state.currentStep} of 6.
              </span>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleResetSession}
                className="text-blue-700 hover:text-red-700 font-semibold underline underline-offset-2 flex items-center gap-1 transition-colors"
              >
                <RotateCcw size={11} /> Start Fresh
              </button>
              <button
                type="button"
                onClick={() => setShowRestoredBanner(false)}
                className="p-1 rounded-md text-blue-600 hover:bg-blue-100/60 transition-colors"
                title="Dismiss banner"
              >
                <X size={14} />
              </button>
            </div>
          </div>
        )}

        <div className="flex-1 overflow-hidden z-10 p-8 md:p-12 max-w-7xl mx-auto w-full" style={showTools ? { display: 'none' } : undefined}>
           <StepRenderer 
             step={state.currentStep} 
             state={state}
             updateBrief={updateBrief}
             updateResult={updateResult}
             nextStep={handleNextStep}
           />
        </div>

        {showTools && (
          <div className="flex-1 overflow-hidden z-10 p-8 md:p-12 max-w-7xl mx-auto w-full">
            <PdfToMarkdownTool />
          </div>
        )}
      </main>
    </div>
  );
};

export default App;

