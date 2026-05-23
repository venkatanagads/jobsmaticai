-- ============================================================
-- JobsmaticAI — User Registry Schema
-- Run this in Supabase SQL Editor AFTER your existing schema
-- Tracks every registration for admin visibility + debugging
-- ============================================================

-- ── User registry (admin-visible, RLS allows admin read-all) ──
CREATE TABLE IF NOT EXISTS user_registry (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    email           TEXT NOT NULL,
    full_name       TEXT,
    signup_at       TIMESTAMPTZ DEFAULT now(),
    confirmed_at    TIMESTAMPTZ,                    -- email confirmed
    onboarding_step TEXT DEFAULT 'registered',      -- registered → downloading → installed → active
    agent_installed BOOLEAN DEFAULT false,
    agent_version   TEXT,
    os_platform     TEXT,                           -- macOS / Linux / Windows
    ollama_model    TEXT,                           -- which model they pulled
    last_active_at  TIMESTAMPTZ,
    install_error   TEXT,                           -- any install failure message
    notes           TEXT                            -- admin notes for debugging
);

-- RLS: users can only see their own row; admin sees all
ALTER TABLE user_registry ENABLE ROW LEVEL SECURITY;

CREATE POLICY "user_sees_own_registry" ON user_registry
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "user_updates_own_registry" ON user_registry
    FOR UPDATE USING (auth.uid() = user_id);

-- Admin bypass via service role (used in cloud API admin endpoints)
-- No RLS policy needed for service role — it bypasses RLS by design

-- ── Onboarding events log ──────────────────────────────────────
-- Detailed event trail per user for debugging install issues
CREATE TABLE IF NOT EXISTS onboarding_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    event       TEXT NOT NULL,      -- e.g. 'install_started', 'ollama_downloaded', 'agent_started'
    detail      JSONB DEFAULT '{}', -- any extra context
    created_at  TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE onboarding_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY "user_sees_own_events" ON onboarding_events
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "user_inserts_own_events" ON onboarding_events
    FOR INSERT WITH CHECK (auth.uid() = user_id);

-- ── Auto-create registry row on signup ────────────────────────
CREATE OR REPLACE FUNCTION public.handle_new_user_registry()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO public.user_registry (user_id, email, full_name)
    VALUES (
        NEW.id,
        NEW.email,
        NEW.raw_user_meta_data->>'full_name'
    )
    ON CONFLICT (user_id) DO NOTHING;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS on_auth_user_registry ON auth.users;
CREATE TRIGGER on_auth_user_registry
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE PROCEDURE public.handle_new_user_registry();

-- ── Confirm timestamp when email confirmed ─────────────────────
CREATE OR REPLACE FUNCTION public.handle_user_confirmed()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.email_confirmed_at IS NOT NULL AND OLD.email_confirmed_at IS NULL THEN
        UPDATE public.user_registry
        SET confirmed_at = NEW.email_confirmed_at
        WHERE user_id = NEW.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS on_auth_user_confirmed ON auth.users;
CREATE TRIGGER on_auth_user_confirmed
    AFTER UPDATE ON auth.users
    FOR EACH ROW EXECUTE PROCEDURE public.handle_user_confirmed();
