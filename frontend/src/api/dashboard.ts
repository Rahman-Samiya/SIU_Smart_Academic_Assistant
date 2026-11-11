import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { AdminSummary, StudentDashboard, TeacherDashboard } from "./types";

const get = <T,>(url: string) => async () => (await api.get<T>(url)).data;

export const useAdminDashboard = () =>
  useQuery({ queryKey: ["dashboard", "admin"], queryFn: get<AdminSummary>("/admin/dashboard") });

export const useTeacherDashboard = () =>
  useQuery({ queryKey: ["dashboard", "teacher"], queryFn: get<TeacherDashboard>("/teacher/dashboard") });

export const useStudentDashboard = () =>
  useQuery({ queryKey: ["dashboard", "student"], queryFn: get<StudentDashboard>("/student/dashboard") });
