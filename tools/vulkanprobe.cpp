/* vulkanprobe: checks that vulkan-1.dll (MoltenVK, through Wine) draws, and accepts what moltenvk/patches makes it accept.
 *
 * Everything is offscreen: each drawing case covers a 4x4 target with one triangle and compares the bits of one pixel.
 *   valid        valid pipelines draw as Vulkan says, and layouts over the limits are refused
 *   layouts      0002: a descriptor set as large as the update-after-bind limits
 *   attributes   0003: a vertex shader input with no attribute description reads zeros
 *   inputs       0003: a fragment shader input, or component, that no stage writes reads zeros
 *   integers     0003: a float written to a 32-bit integer attachment keeps its bits, and is never blended
 *   cache        0001: cache data without asking its size first, a cut-off file, and a saved cache used again whole
 * Prints one "check" line per case, then "done". The shaders are in vulkanprobe/.
 * Build: x86_64-w64-mingw32-g++ -std=c++20 -O1 -s -static -I VULKAN_HEADERS -o vulkanprobe64.exe vulkanprobe.cpp */
#define VK_NO_PROTOTYPES
#include <windows.h>
#include <vulkan/vulkan.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
#include "vulkanprobe/shaders.h"

#define FUNCTIONS(X) X(vkCreateDevice) X(vkEnumeratePhysicalDevices) X(vkGetPhysicalDeviceProperties2) \
    X(vkGetPhysicalDeviceMemoryProperties) X(vkGetDeviceQueue) X(vkCreateImage) X(vkGetImageMemoryRequirements) \
    X(vkAllocateMemory) X(vkBindImageMemory) X(vkCreateImageView) X(vkCreateBuffer) X(vkGetBufferMemoryRequirements) \
    X(vkBindBufferMemory) X(vkMapMemory) X(vkCreateShaderModule) X(vkCreatePipelineLayout) X(vkCreateGraphicsPipelines) \
    X(vkCreateCommandPool) X(vkAllocateCommandBuffers) X(vkBeginCommandBuffer) X(vkEndCommandBuffer) \
    X(vkCmdBeginRendering) X(vkCmdEndRendering) X(vkCmdBindPipeline) X(vkCmdBindVertexBuffers) X(vkCmdDraw) \
    X(vkCmdPipelineBarrier) X(vkCmdCopyImageToBuffer) X(vkQueueSubmit) X(vkQueueWaitIdle) \
    X(vkGetDescriptorSetLayoutSupport) X(vkCreateDescriptorSetLayout) X(vkCreatePipelineCache) X(vkGetPipelineCacheData)
#define X(name) static PFN_##name name;
FUNCTIONS(X)
#undef X

typedef std::vector<uint32_t> Words;
static VkPhysicalDevice physical;
static VkDevice device;
static VkQueue queue;
static VkCommandPool pool;

static void check(const char *name, bool ok, const std::string &detail = "")
{
    printf("check\t%s\t%s\t%s\n", name, ok ? "ok" : "failed", detail.c_str());
}

static void need(VkResult result, const char *what)
{
    if (!result) return;
    printf("check\t%s\tfailed\tVkResult %d\n", what, result);
    exit(3);
}
#define NEED(call) need(call, #call)

static uint32_t bits(float f)
{
    uint32_t u;
    memcpy(&u, &f, 4);
    return u;
}

static VkDeviceMemory allocate(const VkMemoryRequirements &req, VkMemoryPropertyFlags want)
{
    VkPhysicalDeviceMemoryProperties props;
    vkGetPhysicalDeviceMemoryProperties(physical, &props);
    uint32_t type = 0;
    while (type < props.memoryTypeCount && (!(req.memoryTypeBits >> type & 1) || (props.memoryTypes[type].propertyFlags & want) != want)) type++;
    VkMemoryAllocateInfo info{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, nullptr, req.size, type};
    VkDeviceMemory memory;
    NEED(vkAllocateMemory(device, &info, nullptr, &memory));
    return memory;
}

static VkBuffer make_buffer(VkDeviceSize size, VkBufferUsageFlags usage, void **map)
{
    VkBufferCreateInfo info{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    info.size = size;
    info.usage = usage;
    VkBuffer buffer;
    NEED(vkCreateBuffer(device, &info, nullptr, &buffer));
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(device, buffer, &req);
    VkDeviceMemory memory = allocate(req, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    NEED(vkBindBufferMemory(device, buffer, memory, 0));
    NEED(vkMapMemory(device, memory, 0, VK_WHOLE_SIZE, 0, map));
    return buffer;
}

/* One pipeline: its two shaders, its targets, and whether it describes location 0 (from buffer 0). */
struct Case
{
    const uint32_t *vert; size_t vert_size;
    const uint32_t *frag; size_t frag_size;
    std::vector<VkFormat> formats{VK_FORMAT_R32G32B32A32_SFLOAT};
    bool position = false;
    bool blend = false;
};
#define SHADERS(vert, frag) vert, sizeof(vert), frag, sizeof(frag)

static VkShaderModule module(const uint32_t *code, size_t size)
{
    static std::map<const uint32_t *, VkShaderModule> made;
    VkShaderModule &m = made[code];
    VkShaderModuleCreateInfo info{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, nullptr, 0, size, code};
    if (!m) NEED(vkCreateShaderModule(device, &info, nullptr, &m));
    return m;
}

static VkResult make_pipeline(const Case &c, VkPipelineCache cache, VkPipeline *pipeline)
{
    static VkPipelineLayout layout;
    VkPipelineLayoutCreateInfo layout_info{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    if (!layout) NEED(vkCreatePipelineLayout(device, &layout_info, nullptr, &layout));
    VkPipelineShaderStageCreateInfo stages[2]{};
    for (auto &stage : stages) stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, stage.pName = "main";
    stages[0].stage = VK_SHADER_STAGE_VERTEX_BIT;
    stages[0].module = module(c.vert, c.vert_size);
    stages[1].stage = VK_SHADER_STAGE_FRAGMENT_BIT;
    stages[1].module = module(c.frag, c.frag_size);
    VkVertexInputBindingDescription binding{0, 8, VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription attribute{0, 0, VK_FORMAT_R32G32_SFLOAT, 0};
    VkPipelineVertexInputStateCreateInfo input{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO, nullptr, 0,
                                               c.position, &binding, c.position, &attribute};
    VkPipelineInputAssemblyStateCreateInfo assembly{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO};
    assembly.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    VkViewport viewport{0, 0, 4, 4, 0, 1};
    VkRect2D scissor{{0, 0}, {4, 4}};
    VkPipelineViewportStateCreateInfo view{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, nullptr, 0, 1, &viewport, 1, &scissor};
    VkPipelineRasterizationStateCreateInfo raster{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO};
    raster.lineWidth = 1;
    VkPipelineMultisampleStateCreateInfo samples{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO};
    samples.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;
    VkPipelineColorBlendAttachmentState attachment{};
    attachment.colorWriteMask = 0xf;
    attachment.blendEnable = c.blend;
    attachment.srcColorBlendFactor = attachment.dstColorBlendFactor = VK_BLEND_FACTOR_ONE;
    attachment.srcAlphaBlendFactor = attachment.dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE;
    std::vector<VkPipelineColorBlendAttachmentState> attachments(c.formats.size(), attachment);
    VkPipelineColorBlendStateCreateInfo blend{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};
    blend.attachmentCount = (uint32_t)attachments.size();
    blend.pAttachments = attachments.data();
    VkPipelineRenderingCreateInfo rendering{VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO};
    rendering.colorAttachmentCount = (uint32_t)c.formats.size();
    rendering.pColorAttachmentFormats = c.formats.data();
    VkGraphicsPipelineCreateInfo info{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, &rendering};
    info.stageCount = 2;
    info.pStages = stages;
    info.pVertexInputState = &input;
    info.pInputAssemblyState = &assembly;
    info.pViewportState = &view;
    info.pRasterizationState = &raster;
    info.pMultisampleState = &samples;
    info.pColorBlendState = &blend;
    info.layout = layout;
    *pipeline = VK_NULL_HANDLE;
    return vkCreateGraphicsPipelines(device, cache, 1, &info, nullptr, pipeline);
}

static uint32_t words(VkFormat format) { return format == VK_FORMAT_R32_UINT ? 1 : 4; }

/* Draws the case over targets cleared to clear, and returns the pixel at (1, 1) of each, one after the other. */
static Words draw(const Case &c, VkPipeline pipeline, float clear)
{
    VkCommandBufferAllocateInfo allocation{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, nullptr, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cmd;
    NEED(vkAllocateCommandBuffers(device, &allocation, &cmd));
    VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    NEED(vkBeginCommandBuffer(cmd, &begin));
    std::vector<VkImage> images;
    std::vector<VkRenderingAttachmentInfo> targets;
    std::vector<uint32_t *> pixels;
    std::vector<VkBuffer> buffers;
    auto barrier = [&](VkImage image, VkImageLayout from, VkImageLayout to) {
        VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
        b.srcAccessMask = b.dstAccessMask = VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT;
        b.oldLayout = from;
        b.newLayout = to;
        b.image = image;
        b.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0, 0, nullptr, 0, nullptr, 1, &b);
    };
    for (VkFormat format : c.formats)
    {
        VkImageCreateInfo info{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        info.imageType = VK_IMAGE_TYPE_2D;
        info.format = format;
        info.extent = {4, 4, 1};
        info.mipLevels = info.arrayLayers = 1;
        info.samples = VK_SAMPLE_COUNT_1_BIT;
        info.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        VkImage image;
        NEED(vkCreateImage(device, &info, nullptr, &image));
        VkMemoryRequirements req;
        vkGetImageMemoryRequirements(device, image, &req);
        NEED(vkBindImageMemory(device, image, allocate(req, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT), 0));
        VkImageViewCreateInfo view_info{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
        view_info.image = image;
        view_info.viewType = VK_IMAGE_VIEW_TYPE_2D;
        view_info.format = format;
        view_info.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        VkRenderingAttachmentInfo target{VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO};
        NEED(vkCreateImageView(device, &view_info, nullptr, &target.imageView));
        target.imageLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
        target.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
        target.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
        for (uint32_t &word : target.clearValue.color.uint32) word = bits(clear);
        void *map;
        buffers.push_back(make_buffer(4 * 4 * 4 * words(format), VK_BUFFER_USAGE_TRANSFER_DST_BIT, &map));
        pixels.push_back((uint32_t *)map);
        images.push_back(image);
        targets.push_back(target);
        barrier(image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL);
    }
    VkRenderingInfo rendering{VK_STRUCTURE_TYPE_RENDERING_INFO};
    rendering.renderArea = {{0, 0}, {4, 4}};
    rendering.layerCount = 1;
    rendering.colorAttachmentCount = (uint32_t)targets.size();
    rendering.pColorAttachments = targets.data();
    vkCmdBeginRendering(cmd, &rendering);
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
    if (c.position)
    {
        const float triangle[] = {-1, -1, 3, -1, -1, 3};
        void *map;
        VkBuffer buffer = make_buffer(sizeof(triangle), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, &map);
        memcpy(map, triangle, sizeof(triangle));
        VkDeviceSize offset = 0;
        vkCmdBindVertexBuffers(cmd, 0, 1, &buffer, &offset);
    }
    vkCmdDraw(cmd, 3, 1, 0, 0);
    vkCmdEndRendering(cmd);
    for (size_t i = 0; i < images.size(); i++)
    {
        barrier(images[i], VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
        VkBufferImageCopy copy{};
        copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
        copy.imageExtent = {4, 4, 1};
        vkCmdCopyImageToBuffer(cmd, images[i], VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buffers[i], 1, &copy);
    }
    NEED(vkEndCommandBuffer(cmd));
    VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};
    submit.commandBufferCount = 1;
    submit.pCommandBuffers = &cmd;
    NEED(vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE));
    NEED(vkQueueWaitIdle(queue));
    Words result;
    for (size_t i = 0; i < pixels.size(); i++)
        for (uint32_t w = 0, n = words(c.formats[i]); w < n; w++) result.push_back(pixels[i][5 * n + w]);
    return result;
}

static void check_pixels(const char *name, const Case &c, const Words &want, float clear = 0, VkPipelineCache cache = VK_NULL_HANDLE)
{
    VkPipeline pipeline;
    VkResult result = make_pipeline(c, cache, &pipeline);
    if (result || !pipeline) return check(name, false, "the pipeline was refused, VkResult " + std::to_string(result));
    Words got = draw(c, pipeline, clear);
    std::string detail;
    char text[32];
    for (size_t i = 0; got != want && i < want.size(); i++)
    {
        snprintf(text, sizeof(text), "%08x not %08x ", got[i], want[i]);
        detail += text;
    }
    check(name, got == want, detail);
}

/* Whether a set of samplers, sampled images, storage images and storage buffers is supported, and can then be made. */
static bool layout_supported(uint32_t samplers, uint32_t images, uint32_t storage, uint32_t buffers, bool after_bind)
{
    VkDescriptorSetLayoutBinding bindings[]{
        {0, VK_DESCRIPTOR_TYPE_SAMPLER, samplers, VK_SHADER_STAGE_ALL}, {1, VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE, images, VK_SHADER_STAGE_ALL},
        {2, VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, storage, VK_SHADER_STAGE_ALL}, {3, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, buffers, VK_SHADER_STAGE_ALL}};
    VkDescriptorBindingFlags flag = after_bind ? VK_DESCRIPTOR_BINDING_PARTIALLY_BOUND_BIT | VK_DESCRIPTOR_BINDING_UPDATE_AFTER_BIND_BIT : 0;
    VkDescriptorBindingFlags flags[]{flag, flag, flag, flag};
    VkDescriptorSetLayoutBindingFlagsCreateInfo flags_info{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_BINDING_FLAGS_CREATE_INFO, nullptr, 4, flags};
    VkDescriptorSetLayoutCreateInfo info{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, &flags_info,
                                         after_bind ? VK_DESCRIPTOR_SET_LAYOUT_CREATE_UPDATE_AFTER_BIND_POOL_BIT : 0u, 4, bindings};
    VkDescriptorSetLayoutSupport support{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_SUPPORT};
    vkGetDescriptorSetLayoutSupport(device, &info, &support);
    VkDescriptorSetLayout layout;
    return support.supported && !vkCreateDescriptorSetLayout(device, &info, nullptr, &layout);
}

static VkPipelineCache make_cache(const std::vector<char> &data, VkResult *result)
{
    VkPipelineCacheCreateInfo info{VK_STRUCTURE_TYPE_PIPELINE_CACHE_CREATE_INFO};
    info.initialDataSize = data.size();
    info.pInitialData = data.data();
    VkPipelineCache cache = VK_NULL_HANDLE;
    *result = vkCreatePipelineCache(device, &info, nullptr, &cache);
    return cache;
}

int main()
{
    setvbuf(stdout, nullptr, _IONBF, 0);
    HMODULE vulkan = LoadLibraryA("vulkan-1.dll");
    auto get = vulkan ? (PFN_vkGetInstanceProcAddr)(void *)GetProcAddress(vulkan, "vkGetInstanceProcAddr") : nullptr;
    if (!get) return printf("check\tvulkan-1.dll\tfailed\tnot loaded\n"), 3;
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo instance_info{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    instance_info.pApplicationInfo = &app;
    VkInstance instance;
    NEED(((PFN_vkCreateInstance)get(nullptr, "vkCreateInstance"))(&instance_info, nullptr, &instance));
#define X(name) if (!(name = (PFN_##name)get(instance, #name))) return printf("check\t" #name "\tfailed\tnot found\n"), 3;
    FUNCTIONS(X)
#undef X
    uint32_t count = 1;
    if (vkEnumeratePhysicalDevices(instance, &count, &physical) < 0 || !count) return printf("check\tdevice\tfailed\tnone\n"), 3;
    VkPhysicalDeviceVulkan12Properties limits{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_PROPERTIES};
    VkPhysicalDeviceProperties2 properties{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2, &limits};
    vkGetPhysicalDeviceProperties2(physical, &properties);
    float priority = 1;
    VkDeviceQueueCreateInfo queue_info{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, nullptr, 0, 0, 1, &priority};
    VkPhysicalDeviceVulkan12Features f12{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
    f12.descriptorIndexing = f12.descriptorBindingPartiallyBound = VK_TRUE;
    f12.descriptorBindingSampledImageUpdateAfterBind = f12.descriptorBindingStorageImageUpdateAfterBind = VK_TRUE;
    f12.descriptorBindingStorageBufferUpdateAfterBind = VK_TRUE;
    VkPhysicalDeviceVulkan13Features f13{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, &f12};
    f13.dynamicRendering = VK_TRUE;
    VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, &f13};
    features.features.independentBlend = VK_TRUE;
    VkDeviceCreateInfo device_info{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, &features};
    device_info.queueCreateInfoCount = 1;
    device_info.pQueueCreateInfos = &queue_info;
    NEED(vkCreateDevice(physical, &device_info, nullptr, &device));
    vkGetDeviceQueue(device, 0, 0, &queue);
    VkCommandPoolCreateInfo pool_info{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    NEED(vkCreateCommandPool(device, &pool_info, nullptr, &pool));

    const Words grey{bits(0.25f), bits(0.5f), bits(0.75f), bits(1)};
    const VkFormat rgba = VK_FORMAT_R32G32B32A32_SFLOAT, r32 = VK_FORMAT_R32_UINT, rgba_int = VK_FORMAT_R32G32B32A32_SINT;
    const Case plain{SHADERS(plain_vert, plain_frag)};
    Case blended = plain;
    blended.blend = true;
    Case specialized{SHADERS(plain_vert, specialized_frag), {rgba, r32}};
    Words specialized_want = grey;
    specialized_want.push_back(7);
    check_pixels("valid: draws", plain, grey);
    check_pixels("valid: blends", blended, {bits(1.25f), bits(1.5f), bits(1.75f), bits(2)}, 1);
    check_pixels("valid: array sized by a constant", specialized, specialized_want);
    const uint32_t samplers = std::min(2048u, limits.maxDescriptorSetUpdateAfterBindSamplers);
    check("valid: layouts over the limits are refused",
          !layout_supported(1, 65536, 4096, 1026, false) && !layout_supported(limits.maxDescriptorSetUpdateAfterBindSamplers + 1, 65536, 1, 1, true));

    check("layouts", layout_supported(samplers, 65536, 4096, 1026, true), std::to_string(samplers) + " samplers, 65536 images");

    Case undescribed{SHADERS(undescribed_vert, plain_frag)};
    undescribed.position = true;
    check_pixels("attributes", undescribed, grey);

    const Case unwritten{SHADERS(plain_vert, unwritten_frag)};
    check_pixels("inputs", unwritten, grey);
    check_pixels("inputs: components", {SHADERS(components_vert, components_frag)}, grey);

    Case integer{SHADERS(plain_vert, plain_frag), {r32}};
    check_pixels("integers: R32_UINT", integer, {bits(0.25f)});
    integer.blend = true;
    check_pixels("integers: not blended", integer, {bits(0.25f)}, 1);
    check_pixels("integers: R32G32B32A32_SINT", {SHADERS(plain_vert, plain_frag), {rgba_int}}, grey);

    VkResult result, again;
    VkPipeline pipeline;
    VkPipelineCache cache = make_cache({}, &result);
    for (const Case &c : {plain, undescribed, unwritten}) make_pipeline(c, cache, &pipeline);
    std::vector<char> data(1 << 20);
    size_t size = data.size();
    result = vkGetPipelineCacheData(device, cache, &size, data.data());
    check("cache: data without asking its size", !result && size, std::to_string(size) + " bytes, VkResult " + std::to_string(result));
    data.resize(size);
    make_cache({data.begin(), data.begin() + size / 2}, &again);
    check("cache: a cut-off file", !again, "VkResult " + std::to_string(again));
    VkPipelineCache second = make_cache(data, &again);
    check_pixels("cache: undescribed attributes from a saved one", undescribed, grey, 0, second);
    check_pixels("cache: unwritten inputs from a saved one", unwritten, grey, 0, second);
    size_t size_again = 0;
    result = vkGetPipelineCacheData(device, second, &size_again, nullptr);
    check("cache: a saved one is used whole", !result && size && size == size_again, std::to_string(size) + " then " + std::to_string(size_again));
    printf("done\t%s\n", properties.properties.deviceName);
    return 0;
}
