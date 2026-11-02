import { create } from "zustand";

type UiState = {
  theme: "light" | "dark";
  courseId: string;
  inspector: string;
  palette: boolean;
  setTheme: (theme: "light" | "dark") => void;
  setCourseId: (id: string) => void;
  setInspector: (text: string) => void;
  setPalette: (open: boolean) => void;
};

const storedTheme = (localStorage.getItem("learnops-theme") as "light" | "dark" | null) ?? "light";
const storedCourse = localStorage.getItem("learnops-course") ?? "";

export const useUi = create<UiState>((set) => ({
  theme: storedTheme,
  courseId: storedCourse,
  inspector: "Select an activity to see its completion rule and your place in the sequence.",
  palette: false,
  setTheme: (theme) => {
    localStorage.setItem("learnops-theme", theme);
    document.documentElement.dataset.theme = theme;
    set({ theme });
  },
  setCourseId: (courseId) => {
    localStorage.setItem("learnops-course", courseId);
    set({ courseId });
  },
  setInspector: (inspector) => set({ inspector }),
  setPalette: (palette) => set({ palette }),
}));

document.documentElement.dataset.theme = storedTheme;
