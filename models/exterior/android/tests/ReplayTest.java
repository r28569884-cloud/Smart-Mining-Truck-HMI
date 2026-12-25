package com.chongqing.carinfo.dms;

import com.chongqing.carinfo.dms.ExteriorAlerts.Box;
import com.chongqing.carinfo.dms.ExteriorAlerts.Event;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;

/** Run on a JDK with no Android SDK. Input: post-NMS boxes from tests/replay.py. */
public final class ReplayTest {
    private static void require(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }

    private static List<Box> boxes(String field) {
        List<Box> result = new ArrayList<>();
        if (!field.isEmpty()) {
            for (String item : field.split("\\|")) {
                String[] b = item.split(":");
                result.add(new Box(b[0], Float.parseFloat(b[2]), Float.parseFloat(b[3]),
                        Float.parseFloat(b[4]), Float.parseFloat(b[5]), Float.parseFloat(b[1])));
            }
        }
        return result;
    }

    private static void boundaries() {
        ExteriorAlerts a = new ExteriorAlerts();
        Box far = new Box("motorcycle", 30, 40, 200, 200, .30f);
        Box near = new Box("motorcycle", 30, 40, 200, 201, .30f);
        Box falseBox = new Box("motorcycle", 0, 0, 300, 300, .95f);
        List<Box> input = Arrays.asList(far, far, falseBox);
        List<Box> empty = Collections.emptyList();
        require(a.update(0,300,300,input,null).isEmpty(), "duplicate boxes");
        require(a.update(0,300,300,input,null).isEmpty(), "duplicate time");
        require(a.update(2000,300,300,input,null).isEmpty(), "sample gap");
        Event start = a.update(2100,300,300,input,null).get(0);
        require(start.level == 2 && start.voiceKey.equals("f_adas_road"), "threshold");
        Event up = a.update(2200,300,300,Collections.singletonList(near),null).get(0);
        require(up.eventId.equals(start.eventId) && up.level == 3, "escalation");
        for (int i = 1; i <= 4; i++) a.update(2200+i*100,300,300,null,empty);
        require(a.active().size() == 1, "skipped model must not clear");
        for (int i = 1; i <= 2; i++) a.update(2600+i*100,300,300,empty,null);
        Event end = a.update(2900,300,300,empty,null).get(0);
        require(end.level == 0 && end.eventId.equals(start.eventId) && end.voiceKey.isEmpty(), "clear");
        require(Float.isNaN(near.distanceM(300,300)), "do not report motorcycle range");
        Box p = new Box("pedestrian", 30, 20, 100, 220, .8f);
        require(Math.abs(p.distanceM(1000,500) - 6.6f) < .001f, "range formula");
        Box cone = new Box("roadblock", 30, 20, 100, 221, .8f);
        Box next = new Box("roadblock", 110, 25, 202, 220, .8f);
        List<Box> distinct = ExteriorAlerts.distinctHazards(Collections.singletonList(p),
                Arrays.asList(cone, next), 300, 300);
        require(distinct.size() == 1 && distinct.get(0) == next, "overlap priority");
        for (String model : Arrays.asList("road_user11","road_hazard11")) {
            for (String label : ExteriorAlerts.labels(model)) {
                a.reset();
                List<Box> item = Collections.singletonList(new Box(label,10,20,60,70,.90f));
                boolean road = model.equals("road_user11");
                for (int t = 0; t < 3; t++)
                    a.update(t,300,300,road ? item : empty,road ? empty : item);
                require(a.active().size()==1 && a.active().get(0).label.equals(label), label);
            }
        }
        ExteriorTtc ttc = new ExteriorTtc();
        for (int i = 0; i < 6; i++) {
            Box v = new Box("vehicle",10,10,110,10+80f/(1.1f-i*.1f),.91f);
            ttc.update(i*100,300,300,Collections.singletonList(v));
        }
        require(ttc.level() == 3 && Math.abs(ttc.seconds() - .6f) < .01f, "TTC synthetic approach");
        require(ttc.update(600,300,300,empty)==0 && Float.isNaN(ttc.seconds()), "target lost");
        ttc.reset();
        for (int i = 0; i < 15; i++) {
            Box v = new Box("vehicle",10,10,110,120,.8f);
            require(ttc.update(i*100,300,300,Collections.singletonList(v))==0, "parked vehicle");
        }
    }

    public static void main(String[] args) throws Exception {
        boundaries();
        List<String> rows = Files.readAllLines(Paths.get(args[0]), StandardCharsets.UTF_8);
        require(rows.size() == 97, "expected 96 samples");
        ExteriorAlerts a = new ExteriorAlerts();
        ExteriorHelmet helmet = new ExteriorHelmet(true);
        int count = 0;
        for (int i = 1; i < rows.size(); i++) {
            String[] r = rows.get(i).split(",", -1);
            int ms = Integer.parseInt(r[0]), size = Integer.parseInt(r[1]);
            require(ms == (i-1)*500, "timestamp row " + i);
            List<Event> changes = a.update(ms,size,size,boxes(r[2]),boxes(r[3]));
            StringJoiner actual = new StringJoiner("|");
            for (Event e : changes) actual.add(e.eventId+":"+e.state+":"+e.level);
            require(r[5].equals(actual.toString()), ms + " ms: " + actual + " vs " + r[5]);
            require(r[6].equals(helmet.update(ms,size,size,boxes(r[4]))), "helmet at " + ms);
            count += changes.size();
        }
        require(count > 0 && a.active().isEmpty(), "missing events or uncleared alert");
        System.out.println("ReplayTest: 96 matched samples, " + count + " matched road changes, all cleared");
    }
}
