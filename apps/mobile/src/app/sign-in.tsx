// AI-assisted: Claude Code (Opus 5.5). S02 Sign in (APP_BLUEPRINT.md §S02, owner decision: email + password, 2 steps).
// Styles from design/mockup/SignIn.dc.html.
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { BackButton, Field, PrimaryButton, ui } from "@/components/ui";
import { useSession } from "@/lib/session";
import { supabase } from "@/lib/supabase";
import { colors, fonts } from "@/theme/tokens";

const USERNAME = /^[a-z0-9_.]{3,20}$/;

export default function SignIn() {
  const { session, profile, refreshProfile } = useSession();
  const [mode, setMode] = useState<"signin" | "create">("signin");
  const [step, setStep] = useState<"email" | "user">("email");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uname, setUname] = useState("");
  const [display, setDisplay] = useState("");
  const [taken, setTaken] = useState(false);

  useEffect(() => {
    if (session && profile) router.replace("/feed");
    else if (session && !profile) setStep("user");
  }, [session, profile]);

  const u = uname.trim().toLowerCase();
  useEffect(() => {
    if (!USERNAME.test(u)) return;
    const t = setTimeout(async () => {
      const { data } = await supabase.from("profiles").select("id").eq("username", u).maybeSingle();
      setTaken(!!data);
    }, 300);
    return () => clearTimeout(t);
  }, [u]);

  const emailOk = /^\S+@\S+\.\S+$/.test(email.trim());
  const valid = emailOk && password.length >= 8;

  async function submit() {
    setBusy(true);
    setError(null);
    const creds = { email: email.trim(), password };
    const { data, error: e } = mode === "create"
      ? await supabase.auth.signUp(creds)
      : await supabase.auth.signInWithPassword(creds);
    setBusy(false);
    if (e) {
      setError(mode === "create"
        ? (/registered|exists/i.test(e.message) ? "An account with this email already exists" : e.message)
        : "Wrong email or password");
      return;
    }
    if (mode === "create" && data.user && !data.session) {
      setError("Check the Supabase setting: email confirmation must be off.");
      return;
    }
    if (mode === "create") setStep("user");
  }

  async function saveUsername() {
    if (!session) return;
    setBusy(true);
    setError(null);
    const { error: e } = await supabase.from("profiles").insert({
      id: session.user.id, username: u, display_name: display.trim() || u,
    });
    setBusy(false);
    if (e) {
      setError(/duplicate|unique/i.test(e.message) ? `@${u} is taken` : e.message);
      return;
    }
    await refreshProfile();
    router.replace("/feed");
  }

  const ubad = !USERNAME.test(u);
  const umsg = ubad ? "3–20 letters, numbers, _ or ." : taken ? `@${u} is taken` : `@${u} is available`;
  const ucol = ubad || taken ? colors.danger : colors.success;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ flexGrow: 1, paddingTop: 8, paddingHorizontal: 20, paddingBottom: 32, maxWidth: 480, width: "100%", alignSelf: "center" }}
          keyboardShouldPersistTaps="handled">
          <View style={{ marginLeft: -12 }}>
            <BackButton onPress={async () => {
              if (step === "user") { await supabase.auth.signOut(); setStep("email"); } else if (router.canGoBack()) router.back();
            }} />
          </View>
          {step === "email" ? (
            <>
              <Text style={[ui.h1, { marginTop: 16 }]}>{mode === "create" ? "Create your account" : "Sign in"}</Text>
              <Text style={ui.sub}>Find small adventures around Durham, picked for you.</Text>
              <View style={{ flexDirection: "row", backgroundColor: colors.tint, borderRadius: 10, padding: 4, marginTop: 24 }}>
                {(["signin", "create"] as const).map((m) => (
                  <Pressable key={m} onPress={() => { setMode(m); setError(null); }} accessibilityRole="tab"
                    accessibilityState={{ selected: mode === m }}
                    style={{ flex: 1, height: 40, borderRadius: 8, alignItems: "center", justifyContent: "center",
                      backgroundColor: mode === m ? "#FFFFFF" : "transparent" }}>
                    <Text style={{ fontFamily: fonts.bodySemi, fontSize: 14, color: mode === m ? colors.ink : colors.ink2 }}>
                      {m === "signin" ? "Sign in" : "Create account"}
                    </Text>
                  </Pressable>
                ))}
              </View>
              <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address"
                autoComplete="email" placeholder="you@example.com" />
              <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry={!show}
                autoComplete={mode === "create" ? "new-password" : "current-password"} onSubmitEditing={() => valid && submit()}
                hint={mode === "create" ? "At least 8 characters." : undefined} error={error}
                right={<Pressable onPress={() => setShow(!show)} hitSlop={8}>
                  <Text style={{ fontFamily: fonts.bodyBold, color: colors.primary, fontSize: 14 }}>{show ? "Hide" : "Show"}</Text>
                </Pressable>} />
              <PrimaryButton label={mode === "create" ? "Create account" : "Sign in"} onPress={submit} disabled={!valid}
                busy={busy} style={{ marginTop: 20 }} />
            </>
          ) : (
            <>
              <Text style={[ui.h1, { marginTop: 16 }]}>Pick a username</Text>
              <Text style={ui.sub}>This is how people find and follow you.</Text>
              <Text style={[ui.lbl, { marginTop: 28 }]}>Username</Text>
              <View style={[ui.inWrap, { borderColor: ucol }]}>
                <Text style={{ fontSize: 16, color: colors.ink2, fontFamily: fonts.body }}>@</Text>
                <TextInput value={uname} onChangeText={(t) => { setUname(t); setTaken(false); }} autoCapitalize="none"
                  autoCorrect={false} accessibilityLabel="Username" style={ui.in} />
              </View>
              <Text style={{ fontSize: 13, marginTop: 8, color: ucol, fontFamily: fonts.bodySemi }}>{umsg}</Text>
              <Field label="Display name" value={display} onChangeText={setDisplay} maxLength={40} error={error} />
              <PrimaryButton label="Continue" onPress={saveUsername} disabled={ubad || taken} busy={busy} style={{ marginTop: 20 }} />
            </>
          )}
          <Text style={{ marginTop: "auto", paddingTop: 24, fontSize: 12, lineHeight: 18, color: colors.ink2, fontFamily: fonts.body }}>
            By continuing you agree to the Terms and Privacy Policy.
          </Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
