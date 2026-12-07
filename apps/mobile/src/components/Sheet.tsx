// AI-assisted: Claude Code; reviewed/modified by Phey.
// Bottom sheet (APP_BLUEPRINT.md §4.5 "Sheets"): white, radius 24 top, 36×4 `line` grab handle, scrim backdrop.
// Closes on drag-down, backdrop tap, or the ✕ the screen renders. Built on @gorhom/bottom-sheet's modal.
import {
  BottomSheetBackdrop, BottomSheetModal, BottomSheetView, type BottomSheetBackdropProps,
} from "@gorhom/bottom-sheet";
import { forwardRef, useCallback, type ReactNode } from "react";
import { StyleSheet } from "react-native";

import { shadows } from "@/theme/shadows";
import { colors } from "@/theme/tokens";

export type SheetRef = BottomSheetModal;

type Props = { children: ReactNode; snapPoints?: (string | number)[]; onDismiss?: () => void };

export const Sheet = forwardRef<BottomSheetModal, Props>(function Sheet({ children, snapPoints, onDismiss }, ref) {
  const backdrop = useCallback((p: BottomSheetBackdropProps) => (
    <BottomSheetBackdrop {...p} appearsOnIndex={0} disappearsOnIndex={-1} pressBehavior="close" opacity={1}
      style={[p.style, { backgroundColor: colors.scrim }]} />
  ), []);
  return (
    <BottomSheetModal
      ref={ref}
      snapPoints={snapPoints}
      enableDynamicSizing={!snapPoints}
      enablePanDownToClose
      onDismiss={onDismiss}
      backdropComponent={backdrop}
      backgroundStyle={styles.background}
      handleIndicatorStyle={styles.handle}
      style={shadows.sheet}
    >
      <BottomSheetView style={styles.content}>{children}</BottomSheetView>
    </BottomSheetModal>
  );
});

const styles = StyleSheet.create({
  background: { backgroundColor: colors.surface, borderTopLeftRadius: 24, borderTopRightRadius: 24 },
  handle: { width: 36, height: 4, backgroundColor: colors.line },
  content: { paddingHorizontal: 20, paddingBottom: 32 },
});
