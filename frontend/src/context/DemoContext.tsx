import React, { createContext, useContext, useState, useMemo } from 'react';
import {
  DEMO_PERSONAS,
  type DemoPersona,
  type DailyTelemetry,
  generatePersonaTelemetry,
} from '../services/demoData';

import type { TelemetrySourceFilter } from '../types/api';

interface DemoContextType {
  isDemoMode: boolean;
  isExplicitDemo: boolean;
  activePersonaId: string;
  activePersona: DemoPersona;
  personas: DemoPersona[];
  activeTelemetry: DailyTelemetry[];
  sourceFilter: TelemetrySourceFilter;
  setSourceFilter: (filter: TelemetrySourceFilter) => void;
  setActivePersonaId: (id: string) => void;
  toggleDemoMode: () => void;
  setDemoMode: (enabled: boolean) => void;
}

const DemoContext = createContext<DemoContextType | undefined>(undefined);

export const DemoProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // Default to Live Account Mode unless the user explicitly enables synthetic demo mode
  const [isDemoMode, setIsDemoMode] = useState<boolean>(() => {
    return localStorage.getItem('cognitive_twin_demo_mode') === 'true';
  });
  const [hasExplicitDemoChoice, setHasExplicitDemoChoice] = useState<boolean>(() => {
    return localStorage.getItem('cognitive_twin_demo_mode') !== null;
  });

  const [activePersonaId, setActivePersonaIdState] = useState<string>(() => {
    const saved = localStorage.getItem('cognitive_twin_demo_persona');
    return saved && DEMO_PERSONAS[saved] ? saved : 'balanced_work';
  });

  const [sourceFilter, setSourceFilterState] = useState<TelemetrySourceFilter>(() => {
    const saved = localStorage.getItem('cognitive_twin_source_filter');
    if (saved === 'user_reported' || saved === 'synthetic_demo' || saved === 'all') {
      return saved;
    }
    return 'all';
  });

  const setSourceFilter = (filter: TelemetrySourceFilter) => {
    setSourceFilterState(filter);
    localStorage.setItem('cognitive_twin_source_filter', filter);
  };

  const setActivePersonaId = (id: string) => {
    if (DEMO_PERSONAS[id]) {
      setActivePersonaIdState(id);
      localStorage.setItem('cognitive_twin_demo_persona', id);
    }
  };

  const toggleDemoMode = () => {
    setHasExplicitDemoChoice(true);
    setIsDemoMode((prev) => {
      const next = !prev;
      localStorage.setItem('cognitive_twin_demo_mode', String(next));
      return next;
    });
  };

  const setDemoMode = (enabled: boolean) => {
    setHasExplicitDemoChoice(true);
    setIsDemoMode(enabled);
    localStorage.setItem('cognitive_twin_demo_mode', String(enabled));
  };

  const activePersona = useMemo(() => {
    return DEMO_PERSONAS[activePersonaId] || DEMO_PERSONAS['balanced_work'];
  }, [activePersonaId]);

  const activeTelemetry = useMemo(() => {
    return generatePersonaTelemetry(activePersonaId, 90);
  }, [activePersonaId]);

  const personas = useMemo(() => {
    return Object.values(DEMO_PERSONAS);
  }, []);

  return (
    <DemoContext.Provider
      value={{
        isDemoMode,
        isExplicitDemo: hasExplicitDemoChoice && isDemoMode,
        activePersonaId,
        activePersona,
        personas,
        activeTelemetry,
        sourceFilter,
        setSourceFilter,
        setActivePersonaId,
        toggleDemoMode,
        setDemoMode,
      }}
    >
      {children}
    </DemoContext.Provider>
  );
};

export const useDemo = (): DemoContextType => {
  const context = useContext(DemoContext);
  if (!context) {
    throw new Error('useDemo must be used within a DemoProvider');
  }
  return context;
};

export const useOptionalDemo = (): {
  sourceFilter: TelemetrySourceFilter;
  setSourceFilter: (filter: TelemetrySourceFilter) => void;
} => {
  const context = useContext(DemoContext);
  const [fallbackFilter, setFallbackFilter] = useState<TelemetrySourceFilter>(() => {
    const saved = localStorage.getItem('cognitive_twin_source_filter');
    if (saved === 'user_reported' || saved === 'synthetic_demo' || saved === 'all') {
      return saved;
    }
    return 'all';
  });

  if (context) {
    return {
      sourceFilter: context.sourceFilter,
      setSourceFilter: context.setSourceFilter,
    };
  }

  return {
    sourceFilter: fallbackFilter,
    setSourceFilter: (filter: TelemetrySourceFilter) => {
      setFallbackFilter(filter);
      localStorage.setItem('cognitive_twin_source_filter', filter);
    },
  };
};
