package com.chongqing.carinfo.dms;

import com.chongqing.carinfo.dms.ExteriorAlerts.Box;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import static com.chongqing.carinfo.dms.ExteriorHelmet.*;

/** 独立 Java 8 测试。合成框仅验证规则，不计入模型检测指标。 */
public final class HelmetTest {
    private static final Box PERSON = new Box("person", 300, 100, 420, 460, .9f);
    private static final Box HEAD = new Box("head", 320, 105, 400, 190, .9f);
    private static final Box HAT = new Box("helmet", 320, 105, 400, 190, .9f);
    private static final Box HAND = new Box("helmet", 350, 300, 430, 380, .9f);
    private static int checks;

    private static void expect(String expected, String actual) {
        checks++;
        if (!expected.equals(actual)) throw new AssertionError(
                "check " + checks + ": expected " + expected + ", actual " + actual);
    }

    private static void scene(boolean fixed, String expected, Box... boxes) {
        ExteriorHelmet gate = new ExteriorHelmet(fixed);
        List<Box> input = Arrays.asList(boxes);
        expect(UNKNOWN, gate.update(0, 640, 480, input));
        expect(UNKNOWN, gate.update(100, 640, 480, input));
        expect(expected, gate.update(200, 640, 480, input));
    }

    public static void main(String[] args) {
        scene(false, WORN, PERSON, HAT);
        scene(false, WORN, HEAD, HAT);
        scene(false, WORN, PERSON, HEAD, HAT);
        scene(false, SUSPECTED_NO_HELMET, HEAD);
        scene(false, SUSPECTED_NO_HELMET, PERSON, HEAD, HAND);
        scene(false, UNKNOWN, PERSON, HAND);
        scene(false, UNKNOWN, PERSON);
        scene(false, UNKNOWN, PERSON, PERSON, HAT);
        scene(false, UNKNOWN, HEAD, HEAD);
        scene(false, UNKNOWN, HAT, HAND);
        scene(false, UNKNOWN, HAT);
        scene(true, WORN, HAT);
        scene(true, UNKNOWN, HAND);
        scene(true, UNKNOWN, new Box("head", 20, 20, 50, 31, .9f));
        scene(true, UNKNOWN, new Box("head", 2, 20, 50, 80, .9f));
        scene(true, UNKNOWN, new Box("head", 10, 20, 50, 80, .29f));
        scene(true, SUSPECTED_NO_HELMET, new Box("head", 10, 20, 50, 80, .30f));
        scene(true, UNKNOWN, new Box("helmet", Float.NaN, 90, 100, 150, .9f));
        scene(true, UNKNOWN, new Box("head", 50, 90, 100, 150, Float.NaN));
        scene(true, UNKNOWN, PERSON, HAT, new Box("head", 10, 20, 50, 80, .9f));

        ExteriorHelmet gate = new ExteriorHelmet();
        List<Box> worn = Arrays.asList(PERSON, HAT);
        List<Box> bare = Arrays.asList(PERSON, HEAD);
        expect(UNKNOWN, gate.update(100, 640, 480, worn));
        expect(UNKNOWN, gate.update(100, 640, 480, bare));
        expect(UNKNOWN, gate.update(90, 640, 480, bare));
        expect(UNKNOWN, gate.update(200, 640, 480, null));
        expect(UNKNOWN, gate.update(300, 640, 480, worn));
        expect(WORN, gate.update(400, 640, 480, worn));
        expect(WORN, gate.update(500, 640, 480, null));
        expect(UNKNOWN, gate.update(600, 640, 480, bare));
        expect(UNKNOWN, gate.update(700, 640, 480, bare));
        expect(SUSPECTED_NO_HELMET, gate.update(800, 640, 480, bare));
        expect(UNKNOWN, gate.update(900, 640, 480, Collections.<Box>emptyList()));
        expect(UNKNOWN, gate.update(1000, 640, 480, worn));
        expect(UNKNOWN, gate.update(1100, 640, 480, worn));
        expect(WORN, gate.update(2100, 640, 480, worn));
        expect(UNKNOWN, gate.update(3101, 640, 480, null));
        expect(UNKNOWN, gate.update(3200, 640, 480, worn));
        expect(UNKNOWN, gate.update(3300, 640, 480, worn));
        expect(UNKNOWN, gate.update(3400, 800, 600, worn));
        expect(UNKNOWN, gate.update(3500, 800, 600, worn));
        expect(WORN, gate.update(3600, 800, 600, worn));
        gate.reset();
        expect(UNKNOWN, gate.update(0, 800, 600, worn));
        expect(UNKNOWN, gate.update(100, 800, 600, worn));
        expect(UNKNOWN, gate.update(1101, 800, 600, worn));
        System.out.println("HelmetTest: " + checks + " checks passed");
    }
}
