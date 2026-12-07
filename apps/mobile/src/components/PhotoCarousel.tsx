// AI-assisted: Claude Code; reviewed/modified by Phey.
// PhotoCarousel: transcribed from design/mockup/Carousel.dc.html. Square, full width, radius 14, horizontal paging
// with snap, "n/N" pill top-right, 7 px dots below (active primary, inactive #D9CFE6). Up to 6 photos.
import { Image } from "expo-image";
import { useState } from "react";
import { FlatList, StyleSheet, Text, View, type LayoutChangeEvent, type NativeScrollEvent, type NativeSyntheticEvent } from "react-native";

import { colors, fonts } from "@/theme/tokens";

export type Photo = { uri: string | number; label?: string };

export function PhotoCarousel({ photos }: { photos: Photo[] }) {
  const [width, setWidth] = useState(0);
  const [index, setIndex] = useState(0);
  const items = photos.slice(0, 6);
  const onLayout = (e: LayoutChangeEvent) => setWidth(e.nativeEvent.layout.width);
  const onEnd = (e: NativeSyntheticEvent<NativeScrollEvent>) =>
    setIndex(Math.round(e.nativeEvent.contentOffset.x / Math.max(1, width)));

  if (items.length === 0) return null;
  return (
    <View onLayout={onLayout}>
      <View style={[styles.track, { height: width || undefined }]}>
        {width > 0 && (
          <FlatList
            data={items}
            horizontal
            pagingEnabled
            showsHorizontalScrollIndicator={false}
            keyExtractor={(_, i) => String(i)}
            onMomentumScrollEnd={onEnd}
            onScrollEndDrag={onEnd}
            getItemLayout={(_, i) => ({ length: width, offset: width * i, index: i })}
            renderItem={({ item, index: i }) => (
              <Image source={item.uri} style={{ width, height: width }} contentFit="cover"
                accessibilityLabel={item.label ?? `Photo ${i + 1} of ${items.length}`} />
            )}
          />
        )}
        <Text style={styles.counter} accessibilityLabel={`Photo ${index + 1} of ${items.length}`}>
          {index + 1}/{items.length}
        </Text>
      </View>
      <View style={styles.dots}>
        {items.map((_, i) => (
          <View key={i} style={[styles.dot, { backgroundColor: i === index ? colors.primary : colors.dotInactive }]} />
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  track: { borderRadius: 14, overflow: "hidden", aspectRatio: 1, width: "100%", backgroundColor: colors.stubPlain },
  counter: {
    position: "absolute", right: 10, top: 10, backgroundColor: colors.counterBg, color: "#FFFFFF", fontFamily: fonts.bodyBold,
    fontSize: 12, borderRadius: 999, paddingVertical: 4, paddingHorizontal: 9, overflow: "hidden",
  },
  dots: { flexDirection: "row", justifyContent: "center", gap: 6, marginTop: 10 },
  dot: { width: 7, height: 7, borderRadius: 3.5 },
});
